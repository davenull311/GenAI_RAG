"""Integration checks across process boundaries without an AI account or GPU."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from genai_rag.index import Index
from genai_rag.ollama import Ollama
from genai_rag.providers import Provider
from genai_rag.web import application

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class Interfaces(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "rag"
        local = httpx.Client(transport=httpx.MockTransport(self.unexpected))
        self.addCleanup(local.close)
        self.index = Index(self.home, Ollama(local))
        self.index.sync([str(EXAMPLES)], None, [])
        self.auth = {"Authorization": "Bearer test"}
        app = application(self.index, Provider("openai", "demo", allow_remote=True), "test", 8765)
        self.ui = TestClient(app, base_url="http://127.0.0.1:8765")
        self.addCleanup(self.ui.close)

    def unexpected(self, req):
        self.fail(f"Network request during offline search: {req.url.host}")

    def test_guard(self):
        self.assertEqual(self.ui.get("/api/status").status_code, 401)
        for extra in ({"Origin": "https://example.com"}, {"Host": "example.com"}):
            self.assertEqual(self.ui.get("/api/status", headers=self.auth | extra).status_code, 403)
        response = self.ui.get("/api/status", headers=self.auth)
        self.assertEqual(response.json()["files"], 2)
        self.assertNotIn(str(EXAMPLES), response.text)
        self.assertIn("no-store", response.headers["cache-control"])

    def test_controls_and_consent(self):
        for path in ("/", "/app.js", "/app.css"):
            self.assertEqual(self.ui.get(path).status_code, 200)
        for mode, status in (("ask", 403), ("search", 200), ("prompt", 200)):
            r = self.ui.post("/api/query", headers=self.auth,
                             json={"mode": mode, "question": "open house"})
            self.assertEqual(r.status_code, status)
            if status == 200:
                self.assertIn("Thursdays", r.json()["sources"][0]["body"])
        invalid = {"mode": "search", "question": "open house", "base_url": "https://example.org"}
        self.assertEqual(self.ui.post("/api/query", headers=self.auth, json=invalid).status_code, 422)
        self.assertEqual(self.ui.post("/api/refresh", headers=self.auth, json={}).status_code, 200)

    def test_cli(self):
        def run(*args):
            return subprocess.run(
                [sys.executable, "-m", "genai_rag", "--home", str(self.home), *args],
                text=True, encoding="utf8", capture_output=True, timeout=30,
                env={**os.environ, "PYTHONUTF8": "1"},
            )

        self.assertEqual(run("index").returncode, 0)
        result = run("search", "open house", "--json")
        self.assertIn("Thursdays", json.loads(result.stdout)["sources"][0]["body"])
        prompt = run("prompt", "camera")
        self.assertNotIn("field-guide.md", prompt.stdout)
        self.assertIn("field-guide.md", prompt.stderr)
        bad = run("ask", "camera", "--provider", "openai", "--model", "demo")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("--allow-remote", bad.stderr)


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_session(self):
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:
            self.skipTest("Install .[mcp] to test the client/server handshake")
        with tempfile.TemporaryDirectory() as temp, httpx.Client(trust_env=False) as client:
            index = Index(Path(temp), Ollama(client))
            index.sync([str(EXAMPLES)], None, [])
            params = StdioServerParameters(command=sys.executable,
                                           args=["-m", "genai_rag", "--home", temp, "mcp"])
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    self.assertEqual([t.name for t in tools], ["search_documents"])
                    result = await session.call_tool("search_documents", {"question": "prefilter"})
                    self.assertFalse(result.isError)
                    self.assertIn("40 hours", result.content[0].text)
                    self.assertNotIn(temp, result.content[0].text)
