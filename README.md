# GenAI RAG

**Ask a question across your folders. Get an answer you can check against the original files.**

An equipment policy lives in a PDF, the maintenance schedule is in a spreadsheet, and the last person who updated either has left the team. Ask *“How long can I borrow the thermal camera, and who checks it?”* GenAI RAG finds the relevant passages and shows them beside the answer. You can see the filename and location behind each reference.

Run a personal search engine and language model on one machine. Keep your files in place. Start with the included workshop demo, then point the same installation at a project directory, a mounted share or a synced cloud folder.

[Quick start](#quick-start) · [Your folders](#your-folders) · [Subscriptions](#use-a-chat-subscription) · [Model options](#choose-an-answer-model) · [Privacy](#privacy-and-limits) · [Troubleshooting](#troubleshooting) · [Developer guide](#developer-guide)

| What you need | How GenAI RAG helps |
|---|---|
| Find a clause, part number or date | Keyword search ranks matching passages. Local embeddings also find related wording. |
| Check an AI answer | Expand its numbered sources and read the text. PDF pages, slide numbers, sheet names and passage numbers provide context. |
| Work without an account | Use local Ollama for both embeddings and answers. After installation and model downloads, local files and models can work offline. |
| Use a chat plan you already have | Copy a grounded prompt to your chat, or connect a supported signed-in desktop or terminal client to a read-only search tool. |
| Change models later | Switch the answer provider without rebuilding your index. The local embedding model is independently configurable. |

Retrieval-augmented generation (RAG) means the app looks up evidence at question time. It does not train a new model on your files. There is no required SaaS account, GPU, vector database server or per-question API fee for the local route. Your hardware, electricity and any external provider usage are still yours to budget for.

## Quick start

Download the repository using **Code → Download ZIP** on [GitHub](https://github.com/davenull311/GenAI_RAG), extract it and open a terminal inside the extracted folder. If you prefer Git, run the following once the change is on `main`.

```sh
git clone https://github.com/davenull311/GenAI_RAG.git
cd GenAI_RAG
```

Choose **one** installation route. Use Docker for the fewest prerequisites or native Python for direct host access, multiple folders and easy integration with local AI clients. They use separate indexes.

### A. Docker Compose

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) or Docker Engine with Compose v2. Start Docker, then run this in the repository.

```sh
docker compose up --build
```

Compose runs Ollama and the app, downloads [Qwen 2.5 1.5B](https://ollama.com/library/qwen2.5:1.5b) and [Nomic Embed Text](https://ollama.com/library/nomic-embed-text), and indexes the two included examples. Wait for the **private link** printed by `rag`. Open the whole link, including the part after `#`, on the same computer. The app uses port 8765 on the host's loopback interface. Ollama has no published port.

Use **Ctrl+C** to stop. `docker compose up` restarts it. `docker compose down` removes the containers and keeps the named volumes. The default Compose setup uses CPU inference. Native Ollama is an easy way to use compatible GPU acceleration.

### B. Native Python on Windows, macOS or Linux

Install [Python 3.11 or newer](https://www.python.org/downloads/) with venv support and [Ollama](https://ollama.com/download). Start Ollama, or make the `ollama` executable available on your PATH so the launcher can start it. Use one of these commands.

```powershell
# Windows PowerShell
py -3 start.py examples
```

```sh
# macOS or Linux
python3 start.py examples
```

The launcher creates `.venv` in the checkout, installs the package and MCP support, pulls missing local models and opens the browser. The printed link also works if your browser does not open. Use **Ctrl+C** to stop. A daemon started by the launcher also stops, while an existing Ollama app stays running.

Budget several GB of free disk for the runtime, models and index. Start with the small default model on a laptop. Larger models need more memory. First launch needs network access for dependencies and weights. For a quick test without Ollama, run `python3 start.py examples --provider search --keywords-only` (Windows users can substitute `py -3`). This enables search and prompt building. To upgrade that index later, run `python3 start.py examples --embed-model nomic-embed-text`.

### Verify the demo

1. Look for **2 files · 2 passages**. Select **Search** and enter `When is the open house?` The guide says 6 PM on Thursdays.
2. Select **Ask** and enter `How long can I borrow the thermal camera?` Check the numbered excerpts for **seven calendar days** in `field-guide.md`. Small models can misread evidence. The excerpt is your reference.
3. Try **Chat prompt** with `When should I replace the laser cutter prefilter?` Inspect the assembled prompt. The maintenance note says **40 hours**. Nothing is submitted to a chat service by this button.

The app treats each question independently. Use **Ctrl+Enter** or **Cmd+Enter** to submit. Choose 1–8 passages, with four as the default. Fewer passages keep prompts shorter.

## Your folders

Only give the app access to folders you intend to search. Use a dedicated subfolder. Avoid whole drives and home directories. Files remain in place. The local index contains a separate copy of extracted text.

### Native paths

Stop the demo, then supply one or more directories together. Quote paths containing spaces.

```powershell
py -3 start.py "$HOME\Documents\Manuals" "$HOME\OneDrive\Project Notes" --exclude "Payroll" --exclude "*.private.md"
```

```sh
python3 start.py "$HOME/Documents/Manuals" "/mnt/team/Project Notes" --exclude "Payroll" --exclude "*.private.md"
```

**Passing folders replaces the complete list for that index.** Omitting them reuses the last successful list. Exclusions are remembered until you supply a replacement set or `--clear-excludes`. Patterns match names or slash-separated paths relative to each root, case-insensitively. Give a directory name to skip its entire subtree. A successful refresh removes omitted, deleted and newly excluded files from search results. It never deletes source files.

Select **Refresh index** after editing documents, or run `genai-rag index`. Refresh reads and hashes eligible files again and reuses the embeddings of unchanged content. A changed embedding model or model digest triggers a rebuild. There is no background watcher.

### Docker paths

Set `RAG_SOURCE` to an existing host directory. Compose mounts it read-only as `/documents`. If you started the demo, stop it first.

```powershell
$env:RAG_SOURCE = "$HOME\Documents\Manuals"
docker compose up
```

```sh
export RAG_SOURCE="$HOME/Documents/Manuals"
docker compose up
```

Keep this variable set on later launches or place `RAG_SOURCE=/absolute/path/to/Manuals` in a local `.env` beside `compose.yaml`. For Windows paths in that file use forward slashes. The default returns to `./examples` if the variable is unset. Configure Docker Desktop file sharing if required. For several independent mounts, use native mode or add extra read-only volume targets and include each target in the `rag.command` list before `--no-browser`.

### Cloud and network drives

Sync OneDrive, Dropbox, iCloud Drive or Google Drive using its desktop client. Mark files **available offline** and pass the local folder. For SMB, NFS, S3 or other object storage, mount it with your OS or an existing tool such as [rclone mount](https://rclone.org/commands/rclone_mount/) first. Make sure the process running GenAI RAG can read it. Native mode is usually simpler for user-session mounts.

The app reads filesystem paths, not share URLs or bucket URIs. It never asks for storage passwords. Reading placeholders may download files and incur traffic or storage costs. Confirm that mounts are healthy before refreshing. A missing root or failed directory walk aborts the update. A mount that appears as a valid **empty** directory looks like a deletion. A failed refresh leaves the last successful snapshot searchable.

### Supported formats

| Source | What is indexed |
|---|---|
| `.txt .md .markdown .rst .csv .tsv .log .json .jsonl` | UTF-8 text, including UTF-8 with BOM. Structured files are searched as text. |
| `.pdf` | Extractable text on each page. Run OCR separately on scans. |
| `.docx` | Paragraphs and tables with separate locations. |
| `.xlsx` | Visible worksheets, row labels and cached values. No recalculation. |
| `.pptx` | Text in slide shapes, with slide numbers. |

Unsupported extensions are ignored. Files over 25 MiB, Office containers expanding beyond 100 MiB, files with over five million extracted characters, unreadable files and empty documents are skipped. The status report shows the count and up to 20 warnings. A skipped replacement drops the earlier text from the next successful snapshot. Images, handwriting, charts and layout may require preprocessing.

## Use a chat subscription

### From any signed-in chat

Select **Chat prompt**, type your question, and click **Build prompt**. Read the text and remove anything you do not want to share. Copy it into [ChatGPT](https://chatgpt.com/), [Claude](https://claude.ai/) or [Gemini](https://gemini.google.com/). Keep the source list open to match the chat's numbered citations. This manual route works without an API key and gives you control over what leaves the computer.

### From a client with local MCP tools

For integrated retrieval, use the native installation and an eligible signed-in client. The Model Context Protocol (MCP) lets the client call `search_documents(question, limit)` over standard input/output. It receives up to eight excerpts, relative filenames and locations. Your client handles sign-in, quotas and answer generation. GenAI RAG never reads chat cookies.

**Authorize only a collection you are comfortable sharing with that client.** A client may issue repeated searches and transmit returned passages to its provider. Use a separate index for sensitive boundaries. The tool has no command execution, file-opening, write or re-index operation. Other tools in your client have their own permissions.

After indexing, find the absolute executable path with `(Resolve-Path .\.venv\Scripts\genai-rag.exe).Path` in PowerShell or `echo "$PWD/.venv/bin/genai-rag"` on macOS/Linux. Replace the quoted path below with that value. Run **only the line for your client**.

```sh
# Sign in to Codex with ChatGPT
codex mcp add my-docs -- "/absolute/path/to/genai-rag" mcp

# Sign in to Claude Code
claude mcp add --transport stdio my-docs -- "/absolute/path/to/genai-rag" mcp

# Sign in to Google Antigravity CLI and select a Gemini model
agy mcp add my-docs -- "/absolute/path/to/genai-rag" mcp
```

Restart the client, check its MCP list, then ask *“Use search_documents to look up the camera loan period. Cite the filename and location.”* Approve only the tool access you intend. For a hybrid index, keep Ollama running or append `--keywords-only` after `mcp`. To scope the tool to a different index, pass `--home "/absolute/path/to/state" mcp` in place of `mcp`. Disable or remove `my-docs` in the client when finished.

See [Codex authentication](https://developers.openai.com/codex/auth) and [MCP](https://developers.openai.com/codex/mcp), [Claude Code MCP](https://code.claude.com/docs/en/mcp), and [Antigravity MCP](https://antigravity.google/docs/mcp/) and [plans](https://antigravity.google/docs/plans/). Access depends on your account, region and administrator settings. These commands register local tools with those clients. A web chat cannot directly start a process on your laptop.

## Choose an answer model

The following commands use `genai-rag` from the native installation. Activate it once per terminal. PowerShell users can also run `.\.venv\Scripts\genai-rag.exe` directly if activation is restricted.

```powershell
.\.venv\Scripts\Activate.ps1
```

```sh
source .venv/bin/activate
```

### Ollama or another self-hosted server

```sh
# Return to the Mistral family used by the original notebooks
genai-rag start --model mistral

# Use an already running OpenAI-compatible server, such as LM Studio or llama.cpp
genai-rag start --provider compatible --base-url http://127.0.0.1:1234/v1 --model YOUR_LOADED_MODEL

# Use a private HTTPS endpoint. Set RAG_SERVER_KEY if it requires a bearer token.
genai-rag start --provider compatible --base-url https://inference.example.org/v1 --model YOUR_MODEL --allow-remote
```

Replace the model identifiers and endpoints with your own. The compatible adapter appends `/chat/completions`. Use a base URL ending in `/v1` for a typical server. Configure an appropriate context window on that server. A loopback server can itself proxy traffic elsewhere, so verify its settings. To run without Ollama at all, add `--keywords-only` when using a different answer provider.

`start` downloads missing Ollama models. `ask`, `search`, `index` and `mcp` expect the relevant local service and weights to be ready. Set `--embed-model nomic-embed-text` to restore hybrid search after a keyword-only build. The embedding choice persists. The answer model, remote permission and provider are launch options and must be specified again on the next launch.

### Direct hosted APIs

Direct API calls require developer credentials and can incur charges. A consumer login is not an API key. Some plans offer credits. Verify the exact terms, available model IDs, data policies and limits in your provider console.

| Provider | CLI value | Key environment variable | Documentation |
|---|---|---|---|
| OpenAI Responses API | `openai` | `OPENAI_API_KEY` | [Quickstart](https://developers.openai.com/api/docs/quickstart) · [billing](https://help.openai.com/en/articles/9039756) |
| Claude Messages API | `claude` | `ANTHROPIC_API_KEY` | [Messages](https://platform.claude.com/docs/en/api/messages/create) · [billing](https://support.claude.com/en/articles/9876003) |
| Gemini generateContent | `gemini` | `GEMINI_API_KEY` | [API reference](https://ai.google.dev/api/generate-content) · [billing](https://ai.google.dev/gemini-api/docs/billing) |

Set just the required variable in the launching process through a secret manager or terminal. Avoid storing keys in the checkout or shell history. The native app does not load `.env` files. For example, to enter an OpenAI key without displaying it in Bash, run `read -rs -p "OpenAI API key: " OPENAI_API_KEY` and then `export OPENAI_API_KEY`. In PowerShell 7 use `$env:OPENAI_API_KEY = Read-Host "OpenAI API key" -MaskInput`. Adapt the variable name for other providers.

```sh
genai-rag start --provider openai --model YOUR_OPENAI_MODEL --allow-remote
genai-rag ask "When is the open house?" --provider claude --model YOUR_CLAUDE_MODEL --allow-remote
genai-rag ask "Who checks the camera?" --provider gemini --model YOUR_GEMINI_MODEL --allow-remote
```

Run these independently. Keep local Ollama available for hybrid retrieval. Hosted answers send the question, selected text, citation IDs and grounding instructions to the chosen provider. The app omits path metadata in direct generation requests. Passages may themselves contain filenames or sensitive information. In the browser, confirm sharing for each remote answer. For full editorial control use **Chat prompt** instead. There is no automatic switch to a paid model when local inference fails.

## Command reference

Use `genai-rag --help` or `genai-rag COMMAND --help` for the full option list.

| Command | Effect |
|---|---|
| `genai-rag start examples` | Prepare models, index the supplied folder and launch the UI. Optional `--port 8766 --no-browser`. |
| `genai-rag index` | Refresh saved folders without launching the browser. Do this after updating files. |
| `genai-rag status` | Show saved roots, exclusions, model digest, counts and warnings as JSON. |
| `genai-rag search "prefilter" -k 2` | Retrieve excerpts and locations without generating an answer. |
| `genai-rag ask "Who checks the camera?" --json` | Generate an answer and return the complete source list as JSON. |
| `genai-rag prompt "When is the open house?"` | Print a prompt to stdout and the citation map to stderr. |
| `genai-rag mcp` | Serve the local search tool over stdio. Normally launched by the client. |

The three query commands accept `--json`, `-k 1` through `-k 8` and questions up to 2,000 characters. `--keywords-only` on a **query** bypasses embeddings for that request. On **start or index** it creates a keyword-only snapshot.

### Separate collections and cleanup

The native default is `~/.genai-rag/index.sqlite3`. Use `RAG_HOME` or the global `--home` option **before** the command to keep independent collections. Each state directory should be on a private, local disk, outside synced folders.

```sh
genai-rag --home ~/.rag-demo index examples --keywords-only
genai-rag --home ~/.rag-demo search "camera"
genai-rag --home ~/.rag-personal start "$HOME/Documents/Manuals"
```

In Compose use `docker compose exec rag genai-rag status` or `docker compose exec rag genai-rag search "camera"`. The index lives in the `state` volume and model weights in `models`. Stop the app and MCP clients before backing up or removing a state directory. To rebuild, move the state directory aside, then supply all desired folders again. Removing `.venv` removes the native dependencies only. Remove individual Ollama weights with `ollama rm MODEL` if no other app needs them. **`docker compose down --volumes` deletes both Compose volumes**, including the index and downloaded weights.

## Privacy and limits

- **Local by default.** The native UI listens on `127.0.0.1`. Compose publishes to loopback only. Each launch creates a fresh private link. Anyone with access to the link and host can query the index. Keep terminal and Docker logs private. Never expose this UI directly to a network. It is a single-user tool without per-document access controls.
- **Model boundaries.** The launcher sets `OLLAMA_NO_CLOUD=1` on a daemon it starts and in Compose. For an existing Ollama installation, see [local-only mode](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features). Cloud-tagged and known remote Ollama aliases are rejected. Only use models and servers you trust.
- **Scope.** Traversal skips dot-prefixed entries, symlinks, junctions, common build directories and several credential-like filenames. See [the exact filters](genai_rag/documents.py). These are convenience filters, not a secret scanner. Use trusted files, narrow roots, read-only mounts and explicit exclusions. Cloud storage clients have their own access and sync behavior.
- **Storage.** SQLite stores readable text, absolute source paths, file hashes and optional vectors. It is not encrypted by this app. Protect the disk and backups. Removing an item from results is not secure erasure. Refresh after changing access rights. Anyone with access to the stored index can read older copies until it is updated or removed.
- **Answers.** Excerpts are untrusted input and can contain instructions. The app gives the answer model no tools. A chat client you connect separately may have tools. Review outputs and permissions. Semantic search returns nearest neighbors even for unrelated questions. The prompt asks for citations and abstention, but cannot guarantee them. Check the passage before acting.
- **Scale.** This is designed for personal collections. Vector ranking scans all embeddings in batches. Indexing hashes every eligible file on refresh. Large shares and slow disks can make those operations expensive. Choose smaller roots or separate collections before indexing a large archive.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `python` or `venv` is missing | Install a supported Python with pip and venv. On Debian-based systems install the matching `python3-venv` package. On Windows try `py -3 --version`. |
| No Ollama connection or missing weights | Open Ollama or run `ollama serve` in another terminal. Check `ollama list`. Run `genai-rag start` to pull missing models. Verify disk space and outbound access for first setup. |
| Slow generation or insufficient memory | Lower the passage count, try a smaller local model or run search-only mode. Close other memory-intensive apps. |
| Web link expired or port occupied | Copy the newest full URL from the terminal. For Compose, view `docker compose logs rag` privately. On native installs, choose another `--port`. |
| Missing files | Run `genai-rag status`, check exclusions, file types, mount availability, sync state and permissions, then refresh. Docker's reader runs as UID 10001. Grant read and directory traversal only for the intended source. |
| Blank scanned PDF | OCR the PDF, save a searchable copy and refresh. |
| Changed vectors or model tag | Run `genai-rag index` with the daemon running. Switching `--embed-model` recomputes vectors. |
| `no such module: fts5` | Use a Python build with SQLite FTS5 enabled or run Compose. |
| API error | Check the exact model ID, environment variable, provider quotas, HTTPS endpoint and `--allow-remote`. Endpoint requests ignore proxy environment variables. |
| Search finds the wrong evidence | Try a rarer term, compare `--keywords-only` to hybrid retrieval, adjust `-k`, or isolate a smaller folder. |

## Developer guide

The original [ChromaDB notebook](ChromaDB.ipynb), [Ollama experiment](Mistal%207B%20-%20LangChain.ipynb) and [Mistral RAG notebook](mistral_langchain_RAG.ipynb) remain here as historical examples. Their paths, package imports and sample slices are specific to those experiments. Use the package for new deployments.

The application carries forward their directory loading, overlapping 1,500-character passages with 100 characters of overlap, local Ollama inference, grounded prompt and source-document reporting. SQLite replaces the separate Chroma store in this path. It commits the manifest, full-text index and vectors together. No notebook execution, remote prompt hub or existing Chroma database is required. Re-index original files to migrate.

| Module | Extension point |
|---|---|
| [documents.py](genai_rag/documents.py) | Add an extension and yield `(locator, text)` sections. Keep page and sheet boundaries intact. |
| [index.py](genai_rag/index.py) | Coordinate one transaction per refresh. Bump `PIPELINE` if extraction or chunking changes. |
| [ollama.py](genai_rag/ollama.py) | Manage local weights and embedding batches. Nomic uses [distinct task prefixes](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5#usage) for documents and queries. |
| [retrieval.py](genai_rag/retrieval.py) | Combine SQLite FTS5 BM25 and cosine rankings using reciprocal rank fusion. Each list contributes `1 / (60 + rank)` per candidate. |
| [providers.py](genai_rag/providers.py) | Add a provider, key mapping and response parser. Require explicit consent for external endpoints. |
| [cli.py](genai_rag/cli.py), [web.py](genai_rag/web.py), [bridge.py](genai_rag/bridge.py) | Reuse the same retrieval routine from the terminal, a FastAPI interface or a read-only MCP server. |

### Use the package in Python

This example works from the repository root with the environment activated. It needs no external calls.

```python
from pathlib import Path
import httpx

from genai_rag.index import Index
from genai_rag.ollama import Ollama
from genai_rag.retrieval import search

with httpx.Client(trust_env=False, timeout=300) as client:
    index = Index(Path.home() / ".rag-demo", Ollama(client))
    index.sync(["examples"], model=None, exclude=[])
    for hit in search(index, "open house", k=2):
        print(hit["source"], hit["locator"], hit["body"])
```

### Tests and upgrades

```sh
python -m pip install -e ".[mcp]"
python -m unittest discover -s tests -v
```

The test suite creates temporary folders and exercises actual PDF and Office parsers, index updates, ranking, rollback, endpoint guards, CLI output and an MCP subprocess. Model HTTP requests are simulated. The [workflow](.github/workflows/check.yml) also defines a separate [live Compose and browser test](tests/smoke_local.py) using the synthetic files and local weights. To reproduce it, leave `RAG_SOURCE` and `RAG_MODEL` unset, run `docker compose up -d --build`, install Playwright with `python -m pip install playwright` and `python -m playwright install chromium`, then run `python tests/smoke_local.py`.

Back up your state before upgrading. Update the checkout or extract the new ZIP, rerun the launcher or rebuild Compose, then review the index status. Check the separate licenses and usage terms of any models or services you select before redistribution or commercial deployment.
