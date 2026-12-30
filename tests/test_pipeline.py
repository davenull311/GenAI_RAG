"""Exercise the real file readers, index, ranking and adapters without paid calls."""

import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from genai_rag import documents
from genai_rag.index import Index
from genai_rag.ollama import EMBED_MODEL, Ollama
from genai_rag.providers import Provider
from genai_rag.retrieval import EMPTY, query, search


class Readers(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(list(documents.split("abcdefghij", 5, 1)), ["abcde", "efghi", "ij"])
        self.assertEqual(list(documents.split("", 5, 0)), [])
        self.assertEqual(len(list(documents.split("x" * 3000))), 3)
        with self.assertRaises(ValueError):
            list(documents.split("oops", 5, 5))

    def test_office(self):
        word = Document()
        word.add_paragraph("Workshop")
        word.add_table(1, 1).cell(0, 0).text = "Thermal camera"
        slides = Presentation()
        slides.slides.add_slide(slides.slide_layouts[0]).shapes.title.text = "Agenda"
        book = Workbook()
        book.active.append(["Total", 42])
        book.create_sheet("Hidden").sheet_state = "hidden"
        for suffix, obj, where, expected in (
            ("docx", word, "table 1", "Thermal camera"),
            ("pptx", slides, "slide 1", "Agenda"),
            ("xlsx", book, "Sheet", "Total | 42"),
        ):
            with self.subTest(suffix=suffix):
                output = BytesIO()
                obj.save(output)
                entries = documents.parse(Path("demo." + suffix), output.getvalue())
                self.assertIn(where, entries[-1][0])
                self.assertIn(expected, entries[-1][1])

    def test_pdf_location(self):
        # Build a real two-page PDF without shipping a binary fixture.
        pdf = PdfWriter()
        pdf.add_blank_page(width=250, height=250)
        page = pdf.add_blank_page(width=250, height=250)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 100 Td (Library) Tj ET")
        page[NameObject("/Contents")] = stream
        output = BytesIO()
        pdf.write(output)
        passages = documents.parse(Path("receipt.pdf"), output.getvalue())
        self.assertEqual(passages, [("page 2 · part 1", "Library")])


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "My files"
        self.root.mkdir()
        self.a = self.root / "a.md"
        self.a.write_text("Bicycle tuneup in March.", encoding="utf8")
        self.paths = [str(self.root)]
        self.sent = []
        self.digest = "first"
        self.embed_error = False
        self.alias = False
        self.client = httpx.Client(transport=httpx.MockTransport(self.respond))
        self.addCleanup(self.client.close)
        self.index = Index(self.base / "state", Ollama(self.client))

    def respond(self, request):
        """Predictable vectors make exact nearest-neighbor assertions possible."""
        data = json.loads(request.content) if request.content else {}
        path = request.url.path
        self.sent.append((request, data))
        if path == "/api/tags":
            response = {"models": [{"name": "nomic-embed-text:latest", "digest": self.digest},
                                   {"name": "qwen2.5:1.5b", "digest": "chat"}]}
        elif path == "/api/show":
            response = {"remote_host": "external"} if self.alias else {}
        elif path == "/api/embed":
            if self.embed_error:
                return httpx.Response(503, text="private information")
            response = {"embeddings": [
                [3, 0] if "March" in t or "cycle" in t else [0, 4] for t in data["input"]
            ]}
        elif path == "/api/chat":
            response = {"message": {"content": "March [1]"}}
        elif path == "/v1/responses":
            response = {"output": [{"type": "message", "content": [
                {"type": "output_text", "text": "March [1]"}]}]}
        elif path == "/v1/messages":
            response = {"content": [{"type": "text", "text": "March [1]"}]}
        elif path.endswith(":generateContent"):
            response = {"candidates": [{"content": {"parts": [{"text": "March [1]"}]}}]}
        elif path == "/v1/chat/completions":
            response = {"choices": [{"message": {"content": "March [1]"}}]}
        else:
            self.fail(f"Unexpected HTTP request: {path}")
        return httpx.Response(200, json=response)


    def test_refresh_and_prune(self):
        other = self.base / "Mount"
        other.mkdir()
        (other / "plan.txt").write_text("coffee")
        self.index.sync(self.paths + [str(other)], None, [])
        self.assertEqual(search(self.index, "coffee")[0]["source"], "Mount/plan.txt")
        self.a.write_text("New policies")
        report = self.index.sync(self.paths, None, [])
        self.assertEqual((report["updated"], report["removed"]), (1, 1))
        self.assertEqual(search(self.index, "March OR coffee"), [])
        self.assertTrue(search(self.index, '"policies* -[]:'))
        self.assertEqual(self.index.sync(self.paths, None, [])["unchanged"], 1)
        self.a.unlink()
        self.assertEqual(self.index.sync(self.paths, None, [])["chunks"], 0)
        self.assertFalse(self.sent)

    def test_missing_root_and_invalid_scope(self):
        self.index.sync(self.paths, None, [])
        for paths in ([], [" "], self.paths * 2, [str(self.base / "missing")],
                      [str(self.index.home)], [str(Path.home())]):
            with self.assertRaises(ValueError):
                self.index.sync(paths, None, [])
        self.assertTrue(search(self.index, "March"))

    def test_exclusions_and_malformed_changes(self):
        for name in (".hidden.md", "credentials.txt", "ignored.txt", "photo.exe"):
            (self.root / name).write_text("outside")
        self.index.sync(self.paths, None, ["ignored.*"])
        self.assertFalse(search(self.index, "outside"))
        self.a.write_bytes(b"\xff\x00")
        report = self.index.sync(self.paths, None, ["ignored.*"])
        self.assertEqual((report["skipped"], report["chunks"]), (1, 0))
        self.assertFalse(search(self.index, "March"))

    def test_link_escape(self):
        external = self.base / "remote"
        external.mkdir()
        (external / "file.txt").write_text("outside")
        try:
            (self.root / "linked").symlink_to(external, target_is_directory=True)
            (self.root / "link.txt").symlink_to(external / "file.txt")
        except OSError:
            self.skipTest("Symlinks not available")
        self.index.sync(self.paths, None, [])
        self.assertFalse(search(self.index, "outside"))

    def test_hybrid_retrieval_and_invalidation(self):
        (self.root / "b.md").write_text("September")
        self.index.sync(self.paths, EMBED_MODEL, [])
        self.assertEqual(search(self.index, "cycle", 1)[0]["source"], "My files/a.md")
        self.assertFalse(search(self.index, "cycle", 1, keywords_only=True))
        calls = [b["input"] for r, b in self.sent if r.url.path.endswith("embed")]
        self.assertTrue(calls[0][0].startswith("search_document: "))
        self.assertEqual(calls[-1], ["search_query: cycle"])
        self.sent.clear()
        self.assertEqual(self.index.sync(self.paths, EMBED_MODEL, [])["unchanged"], 2)
        self.assertFalse(any("input" in body for _, body in self.sent))
        self.digest = "changed"
        with self.assertRaisesRegex(ValueError, "changed"):
            search(self.index, "cycle")
        self.assertEqual(self.index.sync(self.paths, EMBED_MODEL, [])["updated"], 2)

    def test_rollback_on_model_error(self):
        self.index.sync(self.paths, EMBED_MODEL, [])
        self.a.write_text("April")
        self.embed_error = True
        with self.assertRaisesRegex(RuntimeError, "503") as caught:
            self.index.sync(self.paths, EMBED_MODEL, [])
        self.assertNotIn("private information", str(caught.exception))
        self.assertTrue(search(self.index, "March", keywords_only=True))
        self.assertFalse(search(self.index, "April", keywords_only=True))

    def test_local_alias_and_cloud_tag(self):
        self.alias = True
        with self.assertRaises(ValueError):
            self.index.sync(self.paths, EMBED_MODEL, [])
        with self.assertRaises(ValueError):
            self.index.ollama.prepare("example:cloud")
        self.assertFalse(any("input" in body for _, body in self.sent))

    def test_prompt_and_no_match_avoid_generation(self):
        self.index.sync(self.paths, None, [])
        result = query(self.index, "March", "prompt", Provider())
        self.assertIn("Bicycle", result["prompt"])
        self.assertNotIn("a.md", result["prompt"])
        self.assertEqual(query(self.index, "unknown", "ask", Provider())["answer"], EMPTY)
        self.assertFalse(self.sent)
        for k in (0, 9):
            with self.assertRaises(ValueError):
                search(self.index, "March", k)

    @patch.dict(os.environ, {"OPENAI_API_KEY": "open", "ANTHROPIC_API_KEY": "anthropic-test-key",
                             "GEMINI_API_KEY": "gem", "RAG_SERVER_KEY": "private"})
    def test_provider_contracts(self):
        self.index.sync(self.paths, None, [])
        for provider, path, header, value in (
            (Provider(), "/api/chat", "authorization", None),
            (Provider("openai", "demo", allow_remote=True), "/v1/responses", "authorization", "Bearer open"),
            (Provider("claude", "demo", allow_remote=True), "/v1/messages", "x-api-key", "anthropic-test-key"),
            (Provider("gemini", "demo", allow_remote=True),
             "/v1beta/models/demo:generateContent", "x-goog-api-key", "gem"),
            (Provider("compatible", "demo", "http://127.0.0.1:1234/v1"),
             "/v1/chat/completions", "authorization", "Bearer private"),
        ):
            with self.subTest(provider=provider.name):
                result = query(self.index, "March", "ask", provider)
                self.assertEqual(result["answer"], "March [1]")
                req, body = self.sent[-1]
                self.assertEqual(req.url.path, path)
                self.assertEqual(req.headers.get(header), value)
                self.assertIn("Bicycle", str(body))
                self.assertNotIn("a.md", str(body))
                self.assertNotIn(value or "None", str(req.url))

    def test_remote_requires_consent_and_https(self):
        for p in (Provider("openai", "example"),
                  Provider("compatible", "model", "https://example.org/v1"),
                  Provider("compatible", "model", "http://example.org/v1", True),
                  Provider("compatible", "model", "http://user@localhost/v1")):
            with self.assertRaises(ValueError):
                p.answer(self.index.ollama, "system", "question")
        self.assertFalse(self.sent)
