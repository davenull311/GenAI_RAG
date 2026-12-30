"""An incremental SQLite index for personal document collections.

The file manifest, chunks, FTS5 postings and vectors share a transaction, so
a missing mount or failed embedding request leaves the previous snapshot intact.
"""

import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import documents
from .ollama import Ollama

# Bump after changing extraction logic or chunk boundaries.
PIPELINE = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, source TEXT NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    locator TEXT NOT NULL, body TEXT NOT NULL, vector BLOB
);
CREATE INDEX IF NOT EXISTS by_file ON chunks(file_id);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(body, content='chunks', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS add_words AFTER INSERT ON chunks BEGIN
    INSERT INTO words(rowid, body) VALUES (new.id, new.body);
END;
CREATE TRIGGER IF NOT EXISTS remove_words AFTER DELETE ON chunks BEGIN
    INSERT INTO words(words, rowid, body) VALUES ('delete', old.id, old.body);
END;
"""


class Index:
    """Keep one independent document set per private state directory."""

    def __init__(self, home: Path, ollama: Ollama):
        self.home = home.expanduser().resolve()
        self.path = self.home / "index.sqlite3"
        self.ollama = ollama

    @contextmanager
    def connect(self, *, write: bool = False):
        """Give each search a consistent read-only snapshot, including over MCP."""
        if write:
            self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
            db = sqlite3.connect(self.path)
        else:
            if not self.path.is_file():
                raise ValueError("No index yet. Run genai-rag start with a folder first.")
            db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA journal_mode=WAL")
                db.executescript(SCHEMA)
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    @staticmethod
    def settings(db: sqlite3.Connection) -> dict:
        row = db.execute("SELECT data FROM settings WHERE id=1").fetchone()
        return json.loads(row[0]) if row else {}

    def status(self) -> dict:
        if not self.path.exists():
            return {}
        with self.connect() as db:
            return self.settings(db)

    def sync(self, paths: list[str], model: str | None, exclude: list[str]) -> dict:
        """Replace the entire source list. A None model selects keyword-only."""
        roots = documents.roots_for(paths, self.home)
        names = Counter(root.name for root in roots)
        report = {
            "roots": [str(r) for r in roots], "exclude": exclude,
            "updated": 0, "unchanged": 0, "removed": 0, "skipped": 0, "warnings": [],
            "model": model, "digest": self.ollama.identity(model) if model else None,
            "pipeline": PIPELINE,
        }
        with self.connect(write=True) as db:
            old = self.settings(db)
            reuse = all(old.get(k) == report[k] for k in ("model", "digest", "pipeline"))
            remaining = {r["path"]: r["digest"] for r in db.execute("SELECT path,digest FROM files")}
            for n, root in enumerate(roots, 1):
                label = root.name if names[root.name] == 1 else f"{n}-{root.name}"
                for path in documents.files(root, self.home, exclude):
                    source = label + "/" + path.relative_to(root).as_posix()
                    # Content hashes catch same-sized replacements with old mtimes.
                    try:
                        raw = documents.snapshot(path)
                        digest = hashlib.sha256(raw).hexdigest()
                        unchanged = reuse and remaining.get(str(path)) == digest
                        if not unchanged:
                            parts = documents.parse(path, raw)
                    except Exception as exc:
                        # Isolate arbitrary parser errors. Leave this path in
                        # remaining so stale text from a bad replacement is pruned.
                        report["skipped"] += 1
                        if len(report["warnings"]) < 20:
                            reason = str(exc) if type(exc) is ValueError else type(exc).__name__
                            report["warnings"].append(f"{source}: {reason[:140]}")
                        continue

                    remaining.pop(str(path), None)
                    if unchanged:
                        db.execute("UPDATE files SET source=? WHERE path=?", (source, str(path)))
                        report["unchanged"] += 1
                        continue
                    db.execute("DELETE FROM files WHERE path=?", (str(path),))
                    file_id = db.execute("INSERT INTO files(path,source,digest) VALUES(?,?,?)",
                                         (str(path), source, digest)).lastrowid
                    self._insert(db, file_id, parts, model)
                    report["updated"] += 1

            # Cascading deletes also fire the FTS trigger for removed roots.
            db.executemany("DELETE FROM files WHERE path=?", ((p,) for p in remaining))
            report["removed"] = len(remaining)
            report["files"] = db.execute("SELECT count(*) FROM files").fetchone()[0]
            report["chunks"] = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
            report["synced"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            db.execute("INSERT OR REPLACE INTO settings VALUES(1,?)", (json.dumps(report),))
        return report

    def _insert(self, db, file_id: int, parts: list[tuple[str, str]], model: str | None) -> None:
        """Bound memory usage on the model server to 16 passages per request."""
        for start in range(0, len(parts), 16):
            batch = parts[start:start + 16]
            blobs = [None] * len(batch)
            if model:
                vectors = self.ollama.embed(model, [body for _, body in batch])
                blobs = [v.astype("<f4", copy=False).tobytes() for v in vectors]
            db.executemany(
                "INSERT INTO chunks(file_id,locator,body,vector) VALUES(?,?,?,?)",
                ((file_id, loc, body, b) for (loc, body), b in zip(batch, blobs, strict=True)),
            )
