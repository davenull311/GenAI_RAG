"""Manage a local Ollama daemon, downloads and normalized document vectors."""

import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import numpy as np

CHAT_MODEL = "qwen2.5:1.5b"
EMBED_MODEL = "nomic-embed-text"


def checked(response: httpx.Response) -> dict:
    """Never echo response bodies which could contain private input."""
    if not response.is_success:
        raise RuntimeError(f"Model service returned HTTP {response.status_code}. Check model and access.")
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("Model service returned invalid JSON.") from None
    if not isinstance(data, dict) or data.get("error"):
        raise RuntimeError("Model request failed. Check the service log and context size.")
    return data


def tag(model: str) -> str:
    if not model.strip() or "cloud" in model.casefold():
        raise ValueError("Choose a local Ollama model without a cloud tag.")
    return model if ":" in model.split("/")[-1] else model + ":latest"


class Ollama:
    """One local endpoint for indexing and chat. No remote fallback."""

    def __init__(self, client: httpx.Client):
        self.client = client
        self.container = os.getenv("RAG_CONTAINER") == "1"
        self.url = "http://ollama:11434/api/" if self.container else "http://127.0.0.1:11434/api/"

    def call(self, operation: str, **body) -> dict:
        url = self.url + operation
        try:
            response = self.client.post(url, json=body) if body else self.client.get(url)
        except httpx.HTTPError:
            raise RuntimeError("Cannot reach Ollama. Start Ollama locally and retry.") from None
        return checked(response)

    def installed(self) -> dict[str, str]:
        return {row["name"]: row["digest"] for row in self.call("tags")["models"]}

    def identity(self, model: str) -> str:
        """Reject cloud aliases before sending any documents or questions."""
        name = tag(model)
        digest = self.installed().get(name)
        if not digest:
            raise RuntimeError(f"Model {model} is missing. Use start to download it.")
        info = self.call("show", model=model)
        if info.get("remote_model") or info.get("remote_host"):
            raise ValueError("Remote Ollama aliases cannot be used for local inference.")
        return digest

    def prepare(self, model: str) -> None:
        """Only the start command can download missing model weights."""
        if tag(model) not in self.installed():
            print(f"Downloading {model}. This may take several minutes…", file=sys.stderr, flush=True)
            checked(self.client.post(self.url + "pull", timeout=3600,
                                     json={"model": model, "stream": False}))
        self.identity(model)

    def embed(self, model: str, texts: list[str], *, query: bool = False) -> np.ndarray:
        """Apply Nomic's asymmetric task prefixes and normalize for cosine search."""
        if model.split(":")[0] == "nomic-embed-text":
            prefix = "search_query: " if query else "search_document: "
            texts = [prefix + t for t in texts]
        payload = self.call("embed", model=model, input=texts, truncate=False)
        vectors = np.asarray(payload.get("embeddings"), dtype="<f4")
        if vectors.ndim != 2 or len(vectors) != len(texts) or not vectors.shape[1]:
            raise RuntimeError("Wrong embedding batch shape. Check the local model.")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms == 0).any():
            raise RuntimeError("Embedding model returned invalid vectors.")
        return vectors / norms

    @contextmanager
    def running(self, needed: bool):
        """Reuse an existing daemon and stop only a server we started ourselves."""
        child = None
        try:
            if needed:
                try:
                    self.installed()
                except RuntimeError:
                    binary = shutil.which("ollama")
                    if not binary or self.container:
                        raise RuntimeError(
                            "Ollama is unavailable. Install https://ollama.com/download or try "
                            "--provider search --keywords-only for a model-free first run."
                        ) from None
                    env = {**os.environ, "OLLAMA_NO_CLOUD": "1", "OLLAMA_HOST": "127.0.0.1:11434"}
                    child = subprocess.Popen([binary, "serve"], env=env, stdout=sys.stderr)
                    for _ in range(60):
                        time.sleep(0.5)
                        try:
                            self.installed()
                            break
                        except RuntimeError:
                            if child.poll() is not None:
                                raise RuntimeError("Could not start Ollama. Check its log.") from None
                    else:
                        raise RuntimeError("Ollama did not become ready in 30 seconds.")
            yield
        finally:
            if child and child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
