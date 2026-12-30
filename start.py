"""Cross-platform launcher. Run 'python start.py examples' from a clone or ZIP."""

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path


def main() -> int:
    if sys.version_info < (3, 11):
        print("Install Python 3.11 or newer, then run this command again.", file=sys.stderr)
        return 1
    root = Path(__file__).resolve().parent
    env = root / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Creating an isolated Python environment…", flush=True)
        venv.create(env, with_pip=True)

    # Editable installation picks up code changes automatically. Only reinstall
    # dependencies after the manifest changes. Offline restarts need no PyPI.
    stamp = env / "genai-rag-installed"
    version = hashlib.sha256((root / "pyproject.toml").read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text() != version:
        subprocess.run([str(python), "-m", "pip", "install", "-e", ".[mcp]"],
                       cwd=root, check=True)
        stamp.write_text(version)
    # Preserve the caller's working directory for relative source paths.
    return subprocess.call([str(python), "-m", "genai_rag", "start", *sys.argv[1:]])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Setup failed. Check Python venv support and network access. {exc}")
