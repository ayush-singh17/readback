# Readback v0.1

Read an English PDF or web article aloud on the local machine. The server binds to 127.0.0.1. Listening history and flags stay in SQLite. This release has no export or summarization.

## Run

Use Python 3.12 in a virtual environment. On Linux with a CPU, install the CPU build of PyTorch first.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m app.server
```

Open [the test page](http://127.0.0.1:8765/ui/dev.html). Import a PDF or paste an article URL, then press Play. Double-click a sentence to jump, use the page menu or skip to the next heading. Press C to flag the current sentence with up to two heard predecessors. Drag to select a range and choose Flag selection. Reopening the page restores the last document in that browser.

Kokoro downloads the model and the English voice on first use through the standard Hugging Face cache. The first clip can take longer while the model loads. Use `python -m app.server --fake-tts` for silent clips in a separate cache.

The default data directory is `~/.context-compiler`. Set `CC_DATA_DIR` to use another directory outside the repository. Keep the database, audio and models private.

## Local voice test

To use existing Kokoro ONNX weights, install `kokoro-onnx==0.7.0` and set `READBACK_KOKORO_DIR` to the directory containing `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the [Kokoro v1.0 release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0). Unset the variable to use the normal Hugging Face download and cache.

Stop the server before running the suite. The end-to-end test starts its own server on port 8765 and uses real speech.

```sh
python -m pytest tests -s
```
