import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"tests", ".git", ".venv", "venv", "node_modules", "vendor", "dist"}
BANNED = {"flite", "pyflite", "pyttsx3", "gtts", "bs4", "nltk", "spacy", "sqlalchemy", "celery", "kokoro_onnx", "onnxruntime"}


def sources():
    return [p for p in ROOT.rglob("*.py") if not SKIP & set(p.relative_to(ROOT).parts)]


def imports(path):
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_no_banned_libraries():
    assert sources(), "nothing built yet"
    found = {str(p.relative_to(ROOT)): imports(p) & BANNED for p in sources() if imports(p) & BANNED}
    assert not found, found
    calls = [str(p.relative_to(ROOT)) for p in sources() if re.search(r"\bflite\b", p.read_text(), re.I)]
    assert not calls, calls


def test_required_libraries_used():
    assert "kokoro" in imports(ROOT / "audio" / "tts_engine.py")
    assert "trafilatura" in imports(ROOT / "ingestion" / "web_parser.py")


def test_no_alternate_voice_weights():
    files = sources() + [ROOT / "README.md", ROOT / "requirements.txt"]
    pattern = re.compile(r"kokoro[-_]onnx|\.onnx\b|READBACK_KOKORO_DIR", re.I)
    found = [str(p.relative_to(ROOT)) for p in files if p.exists() and pattern.search(p.read_text())]
    assert not found, found
