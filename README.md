# Readback v0.2

Read an English PDF or web article aloud on the local machine. The server binds to 127.0.0.1. Listening history and flags stay in SQLite. Export study notes as Markdown or PDF from the pages you heard and the passages you flagged.

## Run

Install [Ollama](https://ollama.com/) and start the local service on port 11434. Use a local model with a context of at least 16,384 tokens. Set `LLM_MODEL` to its name from `ollama list`. The commands below use a small Qwen model as an example.

Use Python 3.12 in a virtual environment. On Linux with a CPU, install the CPU build of PyTorch first.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m playwright install chromium
ollama pull qwen2.5:1.5b
export LLM_MODEL=qwen2.5:1.5b
python -m app.server
```

Open [the test page](http://127.0.0.1:8765/ui/dev.html). Import a PDF or paste an article URL, then press Play. Double-click a sentence to jump, use the page menu or skip to the next heading. Press C to flag the current sentence with up to two heard predecessors. Drag to select a range and choose Flag selection. Reopening the page restores the last document in that browser.

Kokoro downloads the model and the English voice on first use through the standard Hugging Face cache. The first clip can take longer while the model loads. Use `python -m app.server --fake-tts` for silent clips in a separate cache.

The default data directory is `~/.context-compiler`. Set `CC_DATA_DIR` to use another directory outside the repository. Keep the database, audio and models private.

## Export notes

A page qualifies when you have played at least 80% of its speakable sentences. The model receives the full text of each qualifying body page. The first batch uses six consecutive pages and later batches use four. Flags can include unheard passages and front matter. The model receives the flagged range and up to two surrounding paragraphs on each side.

Use the document ID returned by the import request. Exporting flushes shorter runs and outstanding flags, with a five-minute budget. Playing the last sentence also triggers a flush.

```sh
curl --fail -H 'Content-Type: application/json' -d '{"format":"md"}' \
  "http://127.0.0.1:8765/documents/$DOCUMENT_ID/export" -o notes.md
curl --fail -H 'Content-Type: application/json' -d '{"format":"pdf"}' \
  "http://127.0.0.1:8765/documents/$DOCUMENT_ID/export" -o notes.pdf
```

Each export reads a fresh snapshot of the database. If Ollama is unavailable, flags keep their source text and page references with “explanation pending”. Restarting the server or exporting again retries failed work. An empty document returns HTTP 409.

PDF rendering and diagram validation use Playwright with Chromium. A system Chromium installation also works. Rendering runs offline with Mermaid 11.17.2 from the npm distribution, vendored in `export/vendor` with its license notices. Without Chromium, PDF export returns `RENDERER_MISSING` and Markdown remains available.

## Tests

Stop the server before running the suite. The end-to-end tests start servers on port 8765. Keep the Ollama service running, set `LLM_MODEL` in the test shell, and make sure Chromium and the official Kokoro weights are available.

```sh
python -m pytest tests -s
```
