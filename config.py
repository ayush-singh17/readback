import os
from pathlib import Path

WARMUP_PAGES = 6
LOOKAHEAD_PAGES = 3
LISTENED_RATIO = 0.8
LOOKBACK_SENTENCES = 2
MAX_FLAG_SENTENCES = 20
WEB_PAGE_WORDS = 300
MAX_SENTENCE_CHARS = 600
MIN_PDF_WORDS = 50
MIN_ARTICLE_WORDS = 100
PORT = 8765
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {"http://" + host for host in ALLOWED_HOSTS}
MAX_FETCH_BYTES = 5_000_000
MAX_REDIRECTS = 5
FETCH_TIMEOUT_S = 20
FETCH_USER_AGENT = "Readback/0.1 (https://github.com/ayush-singh17/readback)"
EXPORT_FLUSH_BUDGET_S = 300
DATA_DIR = Path(os.getenv("CC_DATA_DIR", "~/.context-compiler")).expanduser()
SAMPLE_RATE = 24000
VOICE = "af_heart"
KOKORO_REPO = "hexgrad/Kokoro-82M"
