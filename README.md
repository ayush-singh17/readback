# Readback

Readback is a single-user reader for English PDFs and web articles. It reads aloud with Kokoro, follows the current sentence on screen, and turns listening history and saved passages into Markdown or PDF study notes. A local Ollama model writes the explanations.

![Double-click a sentence to start playback, press C to flag it in gold, then export a PDF.](samples/readback.gif)

**[Read the sample notes](samples/build-pipeline.md)** · [View the PDF preview](samples/build-pipeline.png) · [Why I built Readback](#why-i-built-readback) · [Quick start](#quick-start)

In this 18-second demo, the reader has already heard five of the six sentences on the page. The GIF shortens the export wait. Here’s the resulting PDF excerpt, generated with Qwen3 4B through Ollama.

![PDF excerpt showing a Mermaid flowchart from Compile to Test, branching to Deploy or Stop if check fails, followed by the exact quote and explanation.](samples/build-pipeline.png)

[Using the reader](#using-the-reader) · [System design](#system-design) · [Security and privacy](#security-and-privacy) · [Build lessons](#build-lessons) · [Benchmarks](#benchmarks) · [Troubleshooting](#troubleshooting)

## Why I built Readback

Reading technical PDFs and long articles when you are tired usually fails in one of two ways: either you stop reading, or you highlight lines that lose their meaning the moment you revisit them weeks later. Standard read-aloud tools help you finish a chapter, but leave you without usable notes; generic "summarize this PDF" tools skip what actually mattered to *you* and invent context you never read. Readback separates passive listening from note compilation so you can jump through text effortlessly, flag what clicks, and export grounded study notes built strictly from the pages you actually heard.

## Worth reading even if you don't run the app

- **[Seek handling](audio/buffer_queue.py) and [playback epochs](audio/session.py):** drop queued speech after a jump and keep late playback events from moving the resume position.
- **[Guarded URL fetcher](ingestion/fetcher.py):** checks every resolved address, connects to the checked IP and checks each redirect.
- **[Quote checks](synthesis/quote_verifier.py) and [diagram gate](synthesis/diagram_gate.py):** remove repeated fragments and skip diagrams for ordinary prose.
- **[PDF layout handling](ingestion/pdf_parser.py):** uses page geometry to keep figure captions out of the middle of sentences.

## Quick start

Use Python 3.12, Node.js 22.12 or later with npm, and [Ollama](https://ollama.com/). Start the Ollama app or run `ollama serve` in a separate terminal. Readback expects a **local** model with at least 16,384 tokens of context at `127.0.0.1:11434`. The example uses `gemma4:e4b`.

From the repository root on macOS or Linux, create a virtual environment.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
```

For a CPU-only Linux installation, install the CPU build of PyTorch first.

```sh
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
```

Install the dependencies, build the reader, and start the server.

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
npm ci --prefix ui
npm run build --prefix ui
ollama pull gemma4:e4b
export LLM_MODEL=gemma4:e4b
python -m app.server
```

Open [Readback](http://127.0.0.1:8765/). On first use, the official Kokoro package downloads [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) and the `af_heart` voice through the Hugging Face cache. Allow time for the first clip. On later starts, activate the environment, set `LLM_MODEL` in the current shell, and run the server.

## Using the reader

| Action | What happens |
| --- | --- |
| Open a PDF or import an article URL | A new document opens paused at its first speakable body sentence. Reopening restores the saved position. |
| Play, pause or jump | Double-click any sentence to play from there. A single click leaves playback alone. Use the page menu, contents or **Next heading** to navigate. |
| Click **Flag** or press **C** | Save the highlighted sentence, even before pressing Play. The range can include up to two preceding sentences heard since the last jump. **C** works with the page menu focused and leaves text fields alone. A gold underline survives reloads. |
| Select text and choose **Add to Notes** | Save the sentences touched by the selection, up to 20. Saving the same range twice keeps one flag and confirms it was already saved. |
| Export Markdown or PDF | Download a fresh snapshot of the notes. On narrow screens, open the list menu to find the export buttons. |

### What goes into the notes?

Suppose you play eight distinct sentences on a ten-sentence body page, skip two pages, then flag one sentence on the next page. On export, the first page qualifies for a brief. The skipped pages get no briefs. The flag can still produce a quote and explanation.

- **Page briefs** use the entire page once at least 80% of its speakable sentences have finished playing. That includes the remaining unheard text. Replaying a sentence does not increase coverage.
- **Flags** can include front matter and passages you have never played. The model sees the marked range, its containing paragraphs and up to two neighboring paragraphs on each side. This context can cross a page boundary.
- **Quotes** come from stored source text. Touching or overlapping flags can merge into one highlight of up to 20 sentences. A selection quotes the full range. For a hotkey flag, the model chooses a sentence number within the range and the application copies that sentence. Additional examples must match the source after normalization.
- **Explanations** are model output. Readback asks for two to four plain-language sentences. It can also generate key terms, links between flags and a brief, and a flowchart or mind map when useful. Check claims against the quoted passage.

## Why not just paste the chapter into ChatGPT?

A week after highlighting a line about tests, you might forget whether a failure blocks deployment or just triggers a warning. Pasting the chapter into ChatGPT leaves out what you heard, skipped and flagged. Readback uses that history to build your notes and pairs each saved quote with its page number and an explanation based on the surrounding paragraphs.

## System design

The most important design decision was to **separate audio prepared from audio played**. When you open a book, the speech queue can start working through six pages before you press Play. If you jump ahead, those cached pages alone contribute nothing to your notes.

We built the listening loop first (v0.1), added note generation and exports once playback history was reliable (v0.2), then built the React reader around those APIs (v1.0). Sentences make jumps precise. Pages give a summary enough context. Flags let a reader override the coverage rule for one passage.

```mermaid
flowchart TD
    A[PDF or article URL] --> B[Import and segment]
    B --> DB[(SQLite)]
    R[React reader] <--> API[FastAPI]
    API <--> DB
    API --> Q[Kokoro speech queue]
    Q --> W[WAV cache]
    W --> API
    DB --> S[Batch eligible pages and flags]
    S --> O[Local Ollama]
    O --> V[Validate and store notes]
    V --> DB
    DB --> E[Export snapshot]
    E --> M[Markdown]
    E --> P[PDF via Chromium]
```

**Import once.** [Ingestion](ingestion/ingest.py) uses PyMuPDF for PDFs and Trafilatura for articles. It divides articles into virtual pages of about 300 words. Each sentence gets a stable number, a page reference, extracted text for display and a separate speech version. Citations and URLs can disappear from speech while remaining visible. Document IDs use a hash of PDF bytes or extracted article content, so reimporting identical input preserves progress.

**Keep playback responsive.** One FastAPI process serves the reader and API. It runs blocking work in threads so a slow model call leaves the server free to handle a jump. A single [speech worker](audio/buffer_queue.py) caches WAV files. At the default start it queues up to six speakable pages. During playback it normally looks three pages ahead. A seek drops queued work and prioritizes the new sentence. A running synthesis can finish and populate the cache. The browser discards stale audio and reports a sentence as played when its clip ends. Each seek also saves the position and starts a new numbered playback session, called an epoch.

**Keep notes recoverable.** A separate [worker](synthesis/worker.py) schedules local model calls. A lock lets background work and exports share one model call at a time. [SQLite](storage/schema.sql) stores playback events, flags, page assignments, batch status and results. The [scheduler](synthesis/batch_scheduler.py) starts with six consecutive qualifying body pages, then uses groups of four. It can shorten batches to fit the input budget. Export and the last playable sentence trigger processing of shorter runs and outstanding flags.

- **Model calls.** The [Ollama client](synthesis/llm_client.py) requests structured JSON and disables automatic truncation. It allows up to three attempts for ordinary failures and stops immediately on context overflow.
- **Diagrams.** A [separate model call](synthesis/diagram_gate.py) checks for an explicit process or hierarchy. Only then does a second call generate a Mermaid flowchart or mind map. Ordinary prose skips both generation and rendering. Readback discards unsafe or unparseable diagrams.
- **Recovery.** Batch results commit in one transaction. Startup returns interrupted batches to the pending queue. Export allows up to five minutes for pending synthesis, including time spent waiting for the worker. Rendering happens afterward. If a flag still lacks an explanation, the export keeps the quote and page reference with **explanation pending**.

## Security and privacy

The design assumes one person using a trusted machine and a locally installed model. The main concerns during development were other websites reaching a local service, article links pointing at private infrastructure, and untrusted text reaching a model or renderer.

| Concern | Implemented in v1.0 | What to keep in mind |
| --- | --- | --- |
| Browser access | The [server](app/server.py) binds to `127.0.0.1`, checks Host and any supplied Origin, restricts POST content types, and applies a Content Security Policy. The local Vite origin is allowed for development. | There are no accounts or API credentials. Local processes can call the API, and tracking relies on the client reporting playback honestly. Keep the service off shared networks and public tunnels. |
| Article imports | The [fetcher](ingestion/fetcher.py) checks every resolved address, rejects non-global and multicast destinations, connects to a checked IP and repeats the checks on redirects. It allows five redirects, a 5 MB response and a 20-second time budget. | The destination site receives a request. The web response limit does not cap PDF uploads. |
| Document and model content | Structured model responses, source checks for quotes, escaped HTML, strict Mermaid settings and offline [Chromium rendering](export/pdf_compiler.py) constrain what reaches a PDF. | A schema cannot establish factual accuracy or guarantee resistance to prompt injection. Treat generated notes and exported Markdown as untrusted content. |
| Stored data | The browser remembers the last document ID. The server stores extracted text, source URLs, progress, flags and notes in `compiler.db` and audio under `audio/`. | Readback adds no encryption at rest and has no automatic retention policy. Protect the data directory, backups and exports. |

The default directory is `~/.context-compiler`. Set `CC_DATA_DIR` to a private path outside the repository before starting the server to change it. Model caches live separately. The production UI bundles its scripts, icons and fonts. Setup, model downloads and URL imports need network access.

The [request tests](tests/test_v01.py) exercise foreign origins, invalid content types, private redirects, non-public addresses and oversized web responses. These checks cover specific cases. Readback has no independent security assessment documented here.

**Shared deployment would require a different trust model.** Open questions include authentication, per-user storage isolation, resource limits for untrusted files and how long to keep source material.

## Build lessons

| Problem we encountered | What changed |
| --- | --- |
| PDF storage order put captions inside unfinished sentences. Wrapped lists and repeating headers also sounded like prose. | The [PDF parser](ingestion/pdf_parser.py) uses geometry, font information and repeated margins. [Regression tests](tests/test_caption.py) cover labels stored separately from captions. Complex columns can still read out of order. |
| Jumping during synthesis could report a voice failure or move the reader backward. | Superseded requests can finish without a `503`. A [late playback event](audio/session.py) still counts toward coverage, but only the current epoch can update the resume position through `played`. |
| An earlier voice path depended on manually supplied weights. | The app now uses the official Kokoro package and standard Hugging Face cache. A first run still depends on access to the model files. |
| Generated context sometimes echoed the quote. A sentence-count pattern also rejected decimals, quoted terms and abbreviations. | [Quote checks](synthesis/quote_verifier.py) remove repeated fragments. The length guidance lives in the prompt and field description, leaving ordinary punctuation intact. |
| A browser test relied on JavaScript evaluation blocked by the reader’s security policy. | The [reader tests](tests/test_v10.py) now observe the highlighted sentence through its DOM attributes. The policy stayed in place. |

### Known limits

- Input is English text from an article or a PDF with an extractable text layer. There is one voice. Scans need OCR elsewhere. EPUB, cloud sync and in-app editing of saved notes are outside v1.0.
- The browser loads every sentence. Very long books can take more time and memory to open.
- In manual checks, the small model sometimes repeated an idea or emphasized nearby text. The source quote and page reference are the best way to review a takeaway.

## Benchmarks

These are individual v1.0 test runs. Both used the same 20-page synthetic PDF fixture for the voice and export checks. Hardware, model and cache state can change these numbers.

| Run | Full suite | Audio duration | Timed fetch | Markdown + PDF |
| --- | ---: | ---: | ---: | ---: |
| macOS · Apple M5 Pro · 24 GB · Python 3.12.16 | 110 passed in 61.53 s | 33.77 s | 2.87 s | 7.7 s |
| Linux x86-64 · Python 3.12.14 | 110 passed in 150.87 s | 33.77 s | 16.38 s | 34.5 s |

**Voice.** The [real-voice test](tests/test_v01.py) fetches the first clip before starting the timer. It then requests ten more clips, checks non-silent 24 kHz mono WAV data and posts playback acknowledgements. The M5 Pro delivered Kokoro audio at **11.8× real time** during that window (33.77 s ÷ 2.87 s). Buffering can overlap the requests. The timer includes HTTP and database work. On Linux, the server separately logged 13.25 s for the first synthesis, including model loading.

**Export.** The [real-model test](tests/test_v02.py) uses silent test audio, marks two pages heard, flags a passage and times Markdown followed by PDF. Both exports use the same database. The timer includes pending model work and PDF rendering. The test checks that the explanation completed and the response began with the PDF file signature. It does not grade the explanation.

**How to interpret the numbers**

- The Mac used Kokoro for speech and `gemma4:e4b` through Ollama for notes.
- The Linux run used the code at [a27a58d](https://github.com/ayush-singh17/readback/commit/a27a58d15df084b2b7ecbc8e2b0b37bfe5fbc9ee), pytest 9.2.0, CPU PyTorch 2.8.0, Kokoro 0.9.4, Qwen 2.5 1.5B Instruct `Q4_K_M` through Ollama 0.40.26, and system Chromium 156. The Linux build reported Lucide `use client` warnings from Vite.
- An earlier development run took 33.82 s to fetch 33.77 s of audio and failed the real-time check. Measure on your own machine before relying on uninterrupted playback.

### Reproduce the checks

Stop the Python server to free port 8765. Leave Ollama running, set `LLM_MODEL`, and make sure the voice weights and Playwright Chromium are available. The [browser tests](tests/test_v10.py) install locked npm dependencies and rebuild the reader. They use silent audio and an unavailable model to test interaction and fallback behavior separately from the real-service checks. The suite does not measure playback under sustained simultaneous model load.

The URL tests use controlled responses. A live article check during development failed at DNS resolution in the Linux environment. Verify a public URL from the machine where you intend to use Readback.

```sh
python -m pytest tests -s
```

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The reader returns 404 | Build `ui/dist` with `npm run build --prefix ui`, then restart the Python server. The [listening test page](http://127.0.0.1:8765/ui/dev.html) works without the build. |
| The first sentence is slow or fails | Check access to Hugging Face and the local cache. To isolate UI behavior, `python -m app.server --fake-tts` uses silent clips in a separate cache. It still requires `LLM_MODEL`. |
| A URL fails to import | Check DNS and public reachability. The fetcher ignores proxy settings. Paywalls, JavaScript-only pages and articles with fewer than 100 extracted words can fail. |
| Notes say “explanation pending” | Check `ollama list` against `LLM_MODEL`. Export again or restart the server to retry failed work. |
| Export returns `EMPTY` | Finish enough of a body page or save a flag, then export again. |
| PDF export reports `RENDERER_MISSING` | Install Chromium with Playwright. The PDF renderer also checks for a system browser. Markdown remains available. |

## Development and API

For live UI changes, run `npm run dev --prefix ui` alongside the Python server. [Vite](http://127.0.0.1:5173/) proxies document requests to the local API. The lockfile is committed. Build output and `node_modules` are ignored.

The [specification](SPEC.md) records the API, milestones and acceptance criteria. Section 7 supersedes earlier behavior. See [config.py](config.py) for thresholds and [the SQLite schema](storage/schema.sql) for persisted state.

For command-line exports, set `DOCUMENT_ID` to the `document_id` returned by `POST /documents`.

```sh
curl --fail -H 'Content-Type: application/json' -d '{"format":"md"}' \
  "http://127.0.0.1:8765/documents/$DOCUMENT_ID/export" -o notes.md
curl --fail -H 'Content-Type: application/json' -d '{"format":"pdf"}' \
  "http://127.0.0.1:8765/documents/$DOCUMENT_ID/export" -o notes.pdf
```

## Where I'd love feedback or help

Open an issue if you want to try one of these.

- **Note quality:** better prompts or checks so small local models repeat themselves less.
- **Exports and inputs:** EPUB import, Obsidian-friendly frontmatter or Anki card export.
- **Model providers:** optional cloud backends, off by default, with a clear warning that document text would leave your machine. Ollama stays the default.

## License

Readback is licensed under the [GNU Affero General Public License v3.0](LICENSE). Third-party libraries and model weights retain their own licenses.
