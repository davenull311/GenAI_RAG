"""Commands for local indexing, retrieval and explicit generation choices."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

import httpx

from .documents import roots_for
from .index import Index
from .ollama import CHAT_MODEL, EMBED_MODEL, Ollama
from .providers import PROVIDERS, Provider
from .retrieval import query


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="genai-rag", description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.getenv("RAG_HOME", "~/.genai-rag")),
                        help="private state directory, defaults to ~/.genai-rag")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="prepare missing models, refresh folders and open the UI")
    start.add_argument("--port", default=8765, type=int)
    start.add_argument("--no-browser", action="store_true")
    build = sub.add_parser("index", help="refresh the snapshot without starting a web server")
    sub.add_parser("status", help="print index metadata and warnings")
    bridge = sub.add_parser("mcp", help="serve one read-only stdio tool for an AI client")
    ask = sub.add_parser("ask", help="answer with numbered sources")
    search = sub.add_parser("search", help="retrieve passages without an answer model")
    prompt = sub.add_parser("prompt", help="print a grounded prompt for a signed-in chat")
    for cmd in (start, build):
        cmd.add_argument("folders", nargs="*", help="replace all roots, or omit to reuse")
        cmd.add_argument("--exclude", action="append", help="ignore a name or relative glob (repeatable)")
        cmd.add_argument("--clear-excludes", action="store_true", help="remove remembered custom exclusions")
        cmd.add_argument("--embed-model", help=f"local embedding model, initially {EMBED_MODEL}")
    for cmd in (ask, search, prompt):
        cmd.add_argument("question")
        cmd.add_argument("-k", type=int, default=4, help="return 1–8 excerpts")
        cmd.add_argument("--json", action="store_true", help="print machine-readable results")
    for cmd in (start, ask):
        cmd.add_argument("--provider", choices=PROVIDERS, default="ollama")
        cmd.add_argument("--model", help=f"answer model, initially {CHAT_MODEL} for Ollama")
        cmd.add_argument("--base-url", default="http://127.0.0.1:1234/v1", help="compatible API base")
        cmd.add_argument("--allow-remote", action="store_true",
                         help="allow sending questions and selected excerpts to a remote server")
    for cmd in (start, build, ask, search, prompt, bridge):
        cmd.add_argument("--keywords-only", action="store_true",
                         help="skip vectors (start/index rebuilds as keyword-only)")
    return parser


def provider_for(args: argparse.Namespace) -> Provider:
    model = args.model or (CHAT_MODEL if args.provider == "ollama" else "")
    provider = Provider(args.provider, model, args.base_url, args.allow_remote)
    provider.validate()
    return provider


def refresh(index: Index, args: argparse.Namespace) -> None:
    """Persist retrieval preferences only. Never save keys or remote consent."""
    previous = index.status()
    paths = args.folders or previous.get("roots", [])
    roots_for(paths, index.home)
    if args.keywords_only and args.embed_model:
        raise ValueError("Choose either --keywords-only or --embed-model.")
    if args.clear_excludes and args.exclude:
        raise ValueError("Choose either --exclude or --clear-excludes.")
    exclude = [] if args.clear_excludes else args.exclude or previous.get("exclude", [])
    embedding = None if args.keywords_only else args.embed_model or previous.get("model", EMBED_MODEL)
    start = args.command == "start"
    provider = provider_for(args) if start else Provider("search")
    if start and not 1 <= args.port <= 65535:
        raise ValueError("Choose a port between 1 and 65535.")

    with index.ollama.running(start and bool(embedding or provider.name == "ollama")):
        if start:
            for model in (embedding, provider.model if provider.name == "ollama" else None):
                if model:
                    index.ollama.prepare(model)
        print("Scanning selected folders…", file=sys.stderr, flush=True)
        summary = index.sync(paths, embedding, exclude)
        print("{files} files · {chunks} passages · {updated} updated · {unchanged} unchanged · "
              "{removed} removed · {skipped} skipped".format(**summary), file=sys.stderr)
        for note in summary["warnings"]:
            print("Skipped:", note, file=sys.stderr)
        if start:
            from .web import serve

            serve(index, provider, args.port, not args.no_browser)


def dispatch(index: Index, args: argparse.Namespace) -> None:
    """The CLI and browser share the same retrieval and provider code."""
    if args.command in ("start", "index"):
        refresh(index, args)
    elif args.command == "status":
        print(json.dumps(index.status(), indent=2, ensure_ascii=False))
    elif args.command == "mcp":
        from .bridge import serve_mcp

        serve_mcp(index, args.keywords_only)
    else:
        provider = provider_for(args) if args.command == "ask" else Provider("search")
        result = query(index, args.question, args.command, provider, args.k, args.keywords_only)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
            return
        print(result["answer"] or result["prompt"])
        # A redirected prompt excludes filenames. Keep the citation key on stderr.
        stream = sys.stderr if args.command == "prompt" else sys.stdout
        for hit in result["sources"]:
            print(f"\n[{hit['id']}] {hit['source']} · {hit['locator']}", file=stream)
            if args.command == "search":
                print(hit["body"])


def main() -> int:
    args = arguments().parse_args()
    try:
        # Ignore ambient proxies, especially for local inference requests.
        with httpx.Client(timeout=300, trust_env=False, follow_redirects=False) as client:
            dispatch(Index(args.home, Ollama(client)), args)
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError, OSError, sqlite3.Error, httpx.HTTPError) as exc:
        print(f"genai-rag: {exc}", file=sys.stderr)
        return 1
    return 0
