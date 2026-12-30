"""Single-user interface with a per-launch secret and no file-opening API."""

import secrets
import socket
import threading
import time
import webbrowser
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .index import Index
from .providers import Provider
from .retrieval import query

STATIC = Path(__file__).parent / "static"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal["ask", "search", "prompt"]
    k: int = Field(default=4, ge=1, le=8)
    consent: bool = False


def application(index: Index, provider: Provider, token: str, port: int) -> FastAPI:
    """A web request cannot select paths, change providers or inject keys."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    authority = f"127.0.0.1:{port}"
    busy = threading.Lock()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        headers = request.headers
        if headers.get("host") != authority or headers.get("origin") not in (None, "http://" + authority):
            return JSONResponse({"detail": "Use the printed local link."}, status_code=403)
        if request.url.path.startswith("/api/"):
            if not secrets.compare_digest(headers.get("authorization", "").encode(),
                                          ("Bearer " + token).encode()):
                return JSONResponse({"detail": "Reopen the latest link from the terminal."}, status_code=401)
            if request.method == "POST":
                length = headers.get("content-length", "")
                if not length.isdecimal() or len(length) > 6 or int(length) > 32768:
                    return JSONResponse({"detail": "Invalid request size."}, status_code=413)
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            ),
        })
        return response

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/app.js")
    def script():
        return FileResponse(STATIC / "app.js", media_type="text/javascript")

    @app.get("/app.css")
    def styles():
        return FileResponse(STATIC / "app.css", media_type="text/css")

    @app.get("/api/status")
    def status():
        info = index.status()
        return {
            "roots": [Path(r).name for r in info["roots"]],
            "files": info["files"], "chunks": info["chunks"], "model": info["model"],
            "synced": info["synced"], "skipped": info["skipped"], "warnings": info["warnings"],
            "provider": provider.name, "chat": provider.model, "remote": provider.remote,
        }

    @app.post("/api/refresh")
    def refresh():
        if not busy.acquire(blocking=False):
            raise HTTPException(409, "An update is already running.")
        try:
            info = index.status()
            index.sync(info["roots"], info["model"], info["exclude"])
            return status()
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc)) from None
        except Exception:
            raise HTTPException(500, "Refresh failed. Check folder access and run index in a terminal.") from None
        finally:
            busy.release()

    @app.post("/api/query")
    def ask(item: Question):
        if item.mode == "ask" and provider.remote and not item.consent:
            raise HTTPException(403, "Confirm sharing this question and its excerpts first.")
        try:
            return query(index, item.question, item.mode, provider, item.k)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400, str(exc)) from None

    return app


def serve(index: Index, provider: Provider, port: int, browser: bool) -> None:
    """Reserve the port before opening the link, so a port conflict fails closed."""
    container = index.ollama.container
    token = secrets.token_urlsafe(32)
    url = f"http://127.0.0.1:{port}/#{token}"
    with socket.socket() as sock:
        sock.bind(("0.0.0.0" if container else "127.0.0.1", port))
        app = application(index, provider, token, port)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False,
                                               proxy_headers=False, ws="none"))
        print(f"\nOpen this private link on this machine:\n{url}\nPress Ctrl+C to exit.", flush=True)
        if browser and not container:
            def launch():
                while not server.started and not server.should_exit:
                    time.sleep(0.1)
                if server.started:
                    webbrowser.open(url)
            threading.Thread(target=launch, daemon=True).start()
        server.run(sockets=[sock])
