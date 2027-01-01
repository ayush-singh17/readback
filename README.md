# Readback v1.0

Read an English PDF or web article aloud on the local machine. The server binds to 127.0.0.1. Listening history and flags stay in SQLite. Export study notes as Markdown or PDF from the pages you heard and the passages you flagged.

## Run

Install [Ollama](https://ollama.com/) and start the local service on port 11434. Use a local model with a context of at least 16,384 tokens. Set `LLM_MODEL` to its name from `ollama list`. The commands below use a small Qwen model as an example.

Use Python 3.12 in a virtual environment and Node.js 22.12 or later with npm. On Linux with a CPU, install the CPU build of PyTorch first.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m playwright install chromium
npm ci --prefix ui
npm run build --prefix ui
ollama pull qwen2.5:1.5b
export LLM_MODEL=qwen2.5:1.5b
python -m app.server
```

Open [Readback](http://127.0.0.1:8765/). Drop a PDF onto the upload area, choose a file, or paste an article URL and select **Import**. The reader remembers the open document in that browser. It opens at the saved sentence and waits for **Play**.

- Double-click a sentence to play from there. Use the page menu, contents or **Next heading** to jump.
- Press **C** or click **Flag** to save the highlighted sentence, even before playback. The flag includes up to two preceding sentences heard since the last jump. A gold underline marks saved passages and stays visible when you reopen the document. Select text and choose **Add to Notes** to save a specific range of up to 20 sentences.
- Choose **Export Markdown** or **Export PDF** in the sidebar. On narrow screens, the list button opens the contents and export menu.

The production build includes fonts, icons and scripts locally. Rebuild after changing the reader. For development, run `npm run dev --prefix ui` in a separate terminal with the Python server running. [Vite](http://127.0.0.1:5173/) proxies document requests to the local server. The [listening test page](http://127.0.0.1:8765/ui/dev.html) remains available without a build.

Kokoro downloads the model and the English voice on first use through the standard Hugging Face cache. The first clip can take longer while the model loads. Use `python -m app.server --fake-tts` for silent clips in a separate cache.

The default data directory is `~/.context-compiler`. Set `CC_DATA_DIR` to use another directory outside the repository. Keep the database, audio and models private.

## Export notes

A page qualifies when you have played at least 80% of its speakable sentences. The model receives the full text of each qualifying body page. The first batch uses six consecutive pages and later batches use four. Flags can include unheard passages and front matter. The model receives the flagged range and up to two surrounding paragraphs on each side.

Exporting flushes shorter runs and outstanding flags, with a five-minute budget. Playing the last sentence also triggers a flush. For command-line exports, set `DOCUMENT_ID` to the ID returned by the import request.

```sh
curl --fail -H 'Content-Type: application/json' -d '{"format":"md"}' \
  "http://127.0.0.1:8765/documents/$DOCUMENT_ID/export" -o notes.md
curl --fail -H 'Content-Type: application/json' -d '{"format":"pdf"}' \
  "http://127.0.0.1:8765/documents/$DOCUMENT_ID/export" -o notes.pdf
```

Each export reads a fresh snapshot of the database. If Ollama is unavailable, flags keep their source text and page references with “explanation pending”. Restarting the server or exporting again retries failed work. An empty document returns HTTP 409.

PDF rendering and diagram validation use Playwright with Chromium. A system Chromium installation also works. Rendering runs offline with Mermaid 11.17.2 from the npm distribution, vendored in `export/vendor` with its license notices. Without Chromium, PDF export returns `RENDERER_MISSING` and Markdown remains available.

## Tests

Stop the Python server before running the suite. The reader tests run `npm ci` and build the UI, then launch Playwright Chromium. The end-to-end tests start servers on port 8765. Keep the Ollama service running, set `LLM_MODEL` in the test shell, and make sure Chromium and the official Kokoro weights are available.

```sh
python -m pytest tests -s
```
