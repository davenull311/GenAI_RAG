"""Load only selected directories and preserve page, slide and sheet citations."""

import fnmatch
import os
import stat
import zipfile
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

MAX_BYTES = 25 * 1024**2
TEXT = {".md", ".markdown", ".txt", ".rst", ".csv", ".tsv", ".log", ".json", ".jsonl"}
SUPPORTED = TEXT | {".docx", ".pdf", ".pptx", ".xlsx"}
IGNORE = {"node_modules", "__pycache__", "venv", "system volume information", "$recycle.bin"}
PRIVATE = ("*credential*", "*password*", "*secret*", "*private_key*", "*api_key*", "~$*")


def link(path: Path) -> bool:
    """Prune junctions as well as symlinks, but allow cloud placeholder files."""
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or (
        os.name == "nt" and getattr(info, "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
    )


def roots_for(paths: list[str], home: Path) -> list[Path]:
    """A missing mount must abort refresh before old records are removed."""
    roots = []
    for name in paths:
        path = Path(name).expanduser()
        if not name.strip() or not path.is_dir() or link(path):
            raise ValueError(f"Select a readable directory, not a link: {name}")
        root = path.resolve(strict=True)
        if root == Path(root.anchor) or root == Path.home().resolve() or root.is_relative_to(home):
            raise ValueError(f"Choose a specific data folder outside the index: {root}")
        if any(root.is_relative_to(r) or r.is_relative_to(root) for r in roots):
            raise ValueError("Choose distinct, non-overlapping folders.")
        roots.append(root)
    if not roots:
        raise ValueError("Choose at least one folder, for example: genai-rag start examples")
    return roots


def files(root: Path, home: Path, exclude: list[str]) -> Iterator[Path]:
    """Prune directories before descent. Fail a scan if a subtree disappears."""
    def fail(error: OSError) -> None:
        raise error

    def allowed(path: Path) -> bool:
        name = path.name.casefold()
        if name.startswith(".") or name in IGNORE or path == home or link(path):
            return False
        if not path.resolve(strict=True).is_relative_to(root):
            return False
        relative = path.relative_to(root).as_posix().casefold()
        return not any(
            fnmatch.fnmatchcase(name, p.casefold()) or fnmatch.fnmatchcase(relative, p.casefold())
            for p in (*PRIVATE, *exclude)
        )

    for parent, dirs, names in os.walk(root, onerror=fail, followlinks=False):
        base = Path(parent)
        dirs[:] = sorted(d for d in dirs if allowed(base / d))
        for name in sorted(names):
            path = base / name
            if path.suffix.casefold() in SUPPORTED and allowed(path) and path.is_file():
                yield path


def snapshot(path: Path) -> bytes:
    """Hash and parse the same bytes, even if sync replaces the file mid-scan."""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("over 25 MiB")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("over 25 MiB")
    return data


def sections(suffix: str, data: bytes) -> Iterator[tuple[str, str]]:
    """Yield location and text without mixing pages. Never execute Office macros."""
    stream = BytesIO(data)
    if suffix in TEXT:
        text = data.decode("utf-8-sig")
        if "\x00" in text:
            raise ValueError("binary or non-UTF-8 text")
        yield "text", text
        return
    if suffix == ".pdf":
        from pypdf import PdfReader

        for i, page in enumerate(PdfReader(stream).pages, 1):
            yield f"page {i}", page.extract_text() or ""
        return

    # Check expansion before handing Office XML containers to a parser.
    with zipfile.ZipFile(stream) as archive:
        if sum(i.file_size for i in archive.infolist()) > 100 * 1024**2:
            raise ValueError("Office contents exceed 100 MiB")
    stream.seek(0)
    if suffix == ".docx":
        from docx import Document

        doc = Document(stream)
        yield "body", "\n".join(p.text for p in doc.paragraphs)
        for i, table in enumerate(doc.tables, 1):
            yield f"table {i}", "\n".join(
                " | ".join(c.text for c in row.cells) for row in table.rows
            )
    elif suffix == ".pptx":
        from pptx import Presentation

        for i, slide in enumerate(Presentation(stream).slides, 1):
            yield f"slide {i}", "\n".join(getattr(s, "text", "") for s in slide.shapes)
    elif suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                rows = []
                for i, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    values = " | ".join("" if v is None else str(v) for v in row).strip(" |")
                    if values:
                        rows.append(f"Row {i}: {values}")
                    if i % 50 == 0 and rows:
                        yield f"{sheet.title}, rows {i-49}–{i}", "\n".join(rows)
                        rows.clear()
                if rows:
                    yield f"{sheet.title}, through row {i}", "\n".join(rows)
        finally:
            book.close()


def split(text: str, size: int = 1500, overlap: int = 100) -> Iterator[str]:
    """Port the Mistral notebook's 1500/100 split, favoring natural boundaries."""
    if not 0 <= overlap < size:
        raise ValueError("Overlap must be non-negative and smaller than chunk size.")
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Never cut so early that the overlap stalls forward progress.
            lower = start + max(size // 2, overlap + 1)
            for separator in ("\n\n", "\n", ". ", " "):
                cut = text.rfind(separator, lower, end)
                if cut >= 0:
                    end = cut + len(separator)
                    break
        if piece := text[start:end].strip():
            yield piece
        if end == len(text):
            break
        start = end - overlap


def parse(path: Path, data: bytes) -> list[tuple[str, str]]:
    """Each passage gets a stable, human-readable location within its section."""
    result = []
    total = 0
    for label, text in sections(path.suffix.casefold(), data):
        total += len(text)
        if total > 5_000_000:
            raise ValueError("over 5 million extracted characters")
        for i, chunk in enumerate(split(text), 1):
            result.append((f"{label} · part {i}", chunk))
    if not result:
        raise ValueError("no readable text (scans need OCR)")
    return result
