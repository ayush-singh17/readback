import asyncio
import io
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import tokenize
import wave
from pathlib import Path

import httpx
import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASE = "http://127.0.0.1:8765"
PUBLIC_IP = "93.184.216.34"


def pdf_bytes(pages, toc=None):
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=595, height=842)
        for i, line in enumerate(lines):
            page.insert_text((60, 130 + i * 30), line, fontsize=11)
    if toc:
        doc.set_toc(toc)
    return doc.tobytes()


def fixture_f():
    pages = []
    for p in range(1, 21):
        lines = [f"Page {p} item {i} describes a calm river." for i in range(10)]
        if p == 1:
            lines[0] = "Copyright notice for ISBN 9781234567897 applies."
        if p == 2:
            lines[0] = "Contents of this sample book follow."
        pages.append(lines)
    return pdf_bytes(pages, [[1, "Chapter 1", 3]])


def wav_bytes():
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x00" * 2400)
    return out.getvalue()


class FakeSynth:
    def __init__(self):
        self.calls = []
        self.fail = set()
        self.block_text = None
        self.entered = threading.Event()
        self.release = threading.Event()

    def __call__(self, text):
        self.calls.append(text)
        if text == self.block_text:
            self.entered.set()
            self.release.wait(8)
        if text in self.fail:
            raise RuntimeError("tts boom")
        return wav_bytes()


class Net:
    def __init__(self):
        self.dns = {"public.example": [PUBLIC_IP]}
        self.resolved = []
        self.requests = []
        self.reply = lambda request: httpx.Response(404)

    def resolve(self, host):
        self.resolved.append(host)
        return self.dns.get(host, [host])

    def handle(self, request):
        self.requests.append(request)
        return self.reply(request)


class Env:
    def __init__(self, client, app, synth, net, data):
        self.c, self.app, self.synth, self.net, self.data = client, app, synth, net, data

    def upload(self, data, **headers):
        return self.c.post("/documents", content=data, headers={"content-type": "application/pdf", **headers})

    def page(self, doc, n):
        r = self.c.get(f"/documents/{doc}/pages/{n}")
        assert r.status_code == 200, r.text
        return r.json()

    def texts(self, doc, pages):
        return [s["raw_text"] for p in pages for s in self.page(doc, p)["sentences"] if s["tts_text"]]

    def tts(self, doc, seq):
        return self.page(doc, seq // 10 + 1)["sentences"][seq % 10]["tts_text"]

    def seek(self, doc, seq):
        r = self.c.post(f"/documents/{doc}/seek", json={"seq": seq})
        assert r.status_code == 200, r.text
        return r.json()["epoch"]

    def play(self, doc, epoch, *seqs):
        for seq in seqs:
            r = self.c.post(f"/documents/{doc}/played", json={"seq": seq, "epoch": epoch})
            assert r.status_code == 204, r.text

    def flag(self, doc, seq):
        return self.c.post(f"/documents/{doc}/flags", json={"mode": "hotkey", "seq": seq})

    def drain(self):
        async def wait():
            await asyncio.wait_for(self.app.state.queue.drain(), 20)

        self.c.portal.call(wait)

    def rows(self, sql, *args):
        con = sqlite3.connect(self.data / "compiler.db")
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()


@pytest.fixture
def env(tmp_path):
    from fastapi.testclient import TestClient
    from app.server import create_app

    synth, net = FakeSynth(), Net()
    app = create_app(tmp_path, synth=synth, resolve=net.resolve, transport=httpx.MockTransport(net.handle))
    with TestClient(app, base_url=BASE) as client:
        yield Env(client, app, synth, net, tmp_path)
        synth.release.set()


@pytest.fixture
def book(env):
    r = env.upload(fixture_f())
    assert r.status_code == 201, r.text
    return r.json()["document_id"]


def test_01_import(env):
    r = env.upload(fixture_f())
    assert r.status_code == 201, r.text
    doc = r.json()["document_id"]
    assert r.json()["default_start_seq"] == env.page(doc, 3)["sentences"][0]["seq"] == 20
    assert [env.page(doc, n)["kind"] for n in (1, 2, 3)] == ["front_matter", "front_matter", "body"]
    assert [s["seq"] for p in range(1, 21) for s in env.page(doc, p)["sentences"]] == list(range(200))
    meta = env.c.get(f"/documents/{doc}").json()
    assert {"document_id", "title", "source_type", "default_start_seq", "resume_seq", "headings", "pages"} <= set(meta)
    assert {"number", "label", "kind", "first_seq", "sentence_count"} <= set(meta["pages"][0])


def test_02_warmup(env, book):
    expected = [env.page(book, p)["sentences"][i]["tts_text"] for p in range(3, 9) for i in range(10)]
    env.seek(book, 20)
    env.drain()
    assert env.synth.calls == expected


def test_03_steady_state(env, book):
    expected = [env.tts(book, seq) for seq in range(90, 130)]
    env.seek(book, 90)
    env.drain()
    assert env.synth.calls == expected


def test_04_preemption(env, book):
    expected = [env.tts(book, seq) for seq in list(range(114, 120)) + list(range(120, 150))]
    env.synth.block_text = env.tts(book, 20)
    env.seek(book, 20)
    assert env.synth.entered.wait(5)
    env.seek(book, 114)
    env.synth.release.set()
    env.drain()
    assert env.synth.calls[1:] == expected


def test_05_lookback_while_current_still_playing(env, book):
    epoch = env.seek(book, 40)
    env.play(book, epoch, 40, 41)
    r = env.flag(book, 42)
    assert r.status_code == 201, r.text
    assert {"flag_id", "start_seq", "end_seq", "mode", "status"} <= set(r.json())
    assert (r.json()["start_seq"], r.json()["end_seq"]) == (40, 42)
    assert env.rows("select count(*) from play_log where seq=42") == [(0,)]


def test_06_lookback_after_jump(env, book):
    env.play(book, env.seek(book, 99), 99)
    env.seek(book, 10)
    env.seek(book, 100)
    r = env.flag(book, 100)
    assert (r.json()["start_seq"], r.json()["end_seq"]) == (100, 100), r.text


def test_late_played_does_not_move_resume_back(env, book):
    old = env.seek(book, 40)
    env.seek(book, 100)
    env.play(book, old, 40)
    assert env.c.get(f"/documents/{book}").json()["resume_seq"] == 100


def test_07_duplicate_flag(env, book):
    env.play(book, env.seek(book, 40), 40, 41, 42)
    a, b = env.flag(book, 42), env.flag(book, 42)
    assert (a.status_code, b.status_code) == (201, 200)
    assert a.json()["flag_id"] == b.json()["flag_id"]
    assert env.rows("select count(*) from flags") == [(1,)]


def test_selection_reversed_and_too_long(env, book):
    url = f"/documents/{book}/flags"
    r = env.c.post(url, json={"mode": "selection", "start_seq": 52, "end_seq": 50})
    assert (r.json()["start_seq"], r.json()["end_seq"]) == (50, 52), r.text
    r = env.c.post(url, json={"mode": "selection", "start_seq": 0, "end_seq": 20})
    assert r.status_code == 422 and r.json()["code"] == "TOO_LONG", r.text


def block(page, text):
    from storage.models import Block

    return Block(page=page, kind="para", text=text, level=None)


def prose():
    return " ".join(["word"] * 40) + "."


def test_08_front_matter_without_toc():
    from ingestion.front_matter_detector import detect_front_matter

    blocks = [block(1, "ISBN 9781234567897"), block(2, "One .... 1\nTwo .... 5\nThree .... 9"), block(3, prose())]
    assert detect_front_matter(blocks, []) == 3


def test_28_start_page():
    from ingestion.front_matter_detector import detect_front_matter
    from storage.models import RawHeading

    blocks = [block(p, prose()) for p in range(1, 8)]
    toc = [RawHeading(1, "Preface", 3), RawHeading(1, "Chapter in Brief", 4), RawHeading(1, "Chapter 1", 6)]
    assert detect_front_matter(blocks, toc) == 6


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Results improved [14, 18]. See https://x.org/a.", "Results improved. See."),
        ("Shown before [3\u20135].", "Shown before."),
        ("Shown before [3\u20145].", "Shown before."),
        ("[14]", ""),
    ],
)
def test_09_29_sanitizer(raw, expected):
    from ingestion.sanitizer import sanitize

    assert sanitize(raw) == expected


def test_10_scanned_pdf(env):
    doc = pymupdf.open()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    pix.clear_with(200)
    doc.new_page().insert_image(pymupdf.Rect(0, 0, 200, 200), pixmap=pix)
    r = env.upload(doc.tobytes())
    assert r.status_code == 422 and r.json()["code"] == "NO_TEXT", r.text
    assert env.rows("select count(*) from documents") == [(0,)]
    assert env.rows("select count(*) from sentences") == [(0,)]


def test_11_reimport(env):
    data = fixture_f()
    doc = env.upload(data).json()["document_id"]
    env.play(doc, env.seek(doc, 40), 40, 41, 42)
    env.flag(doc, 42)
    sql = "select * from flags", "select position_seq from documents"
    before = [env.rows(q) for q in sql]
    r = env.upload(data)
    assert r.status_code == 200 and r.json()["document_id"] == doc
    assert [env.rows(q) for q in sql] == before


def test_12_tts_failure(env, book):
    bad = env.tts(book, 25)
    env.synth.fail.add(bad)
    r = env.c.get(f"/documents/{book}/sentences/25/audio")
    assert r.status_code == 503 and r.json()["code"] == "TTS_FAILED", r.text
    assert env.synth.calls.count(bad) >= 2
    assert env.rows("select count(*) from play_log where seq=25") == [(0,)]
    assert env.c.get(f"/documents/{book}/sentences/26/audio").status_code == 200


def test_heard_counts_distinct_sentences(env, book):
    from audio.session import listened_pages
    from storage.db import Database

    db = Database(env.data / "compiler.db")
    epoch = env.seek(book, 20)
    for _ in range(10):
        env.play(book, epoch, 20, 21)
    assert 3 not in listened_pages(db, book)
    env.play(book, epoch, *range(22, 28))
    assert 3 in listened_pages(db, book)


@pytest.mark.parametrize("headers", [{"origin": "http://evil.example"}, {"host": "evil.example"}, {"origin": "null"}])
def test_24_foreign_origin_or_host(env, headers):
    r = env.upload(fixture_f(), **headers)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN", r.text
    assert env.rows("select count(*) from documents") == [(0,)]


def test_25_content_type(env):
    r = env.c.post("/documents", content='{"url":"http://public.example/a"}', headers={"content-type": "text/plain"})
    assert r.status_code == 415 and r.json()["code"] == "BAD_CONTENT_TYPE", r.text
    assert env.net.resolved == [] and env.net.requests == []


def test_26_private_redirect(env):
    env.net.reply = lambda request: httpx.Response(302, headers={"location": "http://192.168.1.1/"})
    r = env.c.post("/documents", json={"url": "http://public.example/a"})
    assert r.status_code == 422 and r.json()["code"] == "BLOCKED_ADDRESS", r.text
    assert [(q.url.host, q.headers["host"]) for q in env.net.requests] == [(PUBLIC_IP, "public.example")]


@pytest.mark.parametrize(
    "addresses",
    [["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["::ffff:192.168.1.1"], ["100.64.0.1"], ["224.0.1.1"],
     [PUBLIC_IP, "10.0.0.5"]],
)
def test_non_public_addresses_blocked(env, addresses):
    env.net.dns["public.example"] = addresses
    r = env.c.post("/documents", json={"url": "http://public.example/a"})
    assert r.status_code == 422 and r.json()["code"] == "BLOCKED_ADDRESS", r.text
    assert env.net.requests == []


def test_fetch_over_5mb(env):
    env.net.reply = lambda request: httpx.Response(200, content=b"x" * 5_000_001, headers={"content-type": "text/html"})
    r = env.c.post("/documents", json={"url": "http://public.example/a"})
    assert r.status_code == 422 and r.json()["code"] == "TOO_LARGE", r.text
    assert env.rows("select count(*) from documents") == [(0,)]


def test_27_non_blocking_synth(env, book):
    env.synth.block_text = env.tts(book, 20)
    env.seek(book, 20)
    assert env.synth.entered.wait(5)
    began = time.time()
    assert env.c.get(f"/documents/{book}").status_code == 200
    assert time.time() - began < 1


def test_repo_rules():
    skip = {"tests", ".git", ".venv", "venv", "node_modules", "vendor", "dist"}
    assert (ROOT / "app" / "server.py").exists(), "nothing built yet"
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in (ROOT / "LICENSE").read_text()
    assert (ROOT / ".gitignore").exists()
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    leaked = [f for f in tracked.splitlines() if f.endswith((".db", ".db-wal", ".wav", ".epub"))]
    assert not leaked, leaked
    found = []
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if not path.is_file() or skip & set(rel.parts) or path.name.endswith(".min.js"):
            continue
        if path.suffix == ".py":
            with path.open("rb") as f:
                found += [f"{rel}:{t.start[0]}" for t in tokenize.tokenize(f.readline)
                          if t.type == tokenize.COMMENT and not t.string.startswith("#!")]
        elif path.suffix in {".html", ".js", ".jsx", ".ts", ".tsx", ".css"}:
            for n, line in enumerate(path.read_text().splitlines(), 1):
                if "<!--" in line or "/*" in line or line.strip().startswith("//"):
                    found.append(f"{rel}:{n}")
    assert not found, found


def test_e2e_real_server_real_voice(tmp_path):
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", 8765)) != 0, "port 8765 is busy, stop the other server"
    log = (tmp_path / "server.log").open("w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.server"], cwd=ROOT,
        env=dict(os.environ, CC_DATA_DIR=str(tmp_path)), stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        with httpx.Client(base_url=BASE, timeout=180, trust_env=False) as c:
            for _ in range(240):
                assert proc.poll() is None, (tmp_path / "server.log").read_text()
                try:
                    if c.get("/ui/dev.html").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.5)
            else:
                pytest.fail("server or /ui/dev.html never came up")
            r = c.post("/documents", content=fixture_f(), headers={"content-type": "application/pdf"})
            assert r.status_code == 201, r.text
            doc, start = r.json()["document_id"], r.json()["default_start_seq"]
            epoch = c.post(f"/documents/{doc}/seek", json={"seq": start}).json()["epoch"]
            assert c.get(f"/documents/{doc}/sentences/{start}/audio").status_code == 200
            seconds, began = 0.0, time.time()
            for seq in range(start + 1, start + 11):
                a = c.get(f"/documents/{doc}/sentences/{seq}/audio")
                assert a.status_code == 200, a.text
                with wave.open(io.BytesIO(a.content)) as w:
                    assert (w.getframerate(), w.getnchannels()) == (24000, 1)
                    assert any(w.readframes(w.getnframes())), "silent audio"
                    seconds += w.getnframes() / 24000
                assert c.post(f"/documents/{doc}/played", json={"seq": seq, "epoch": epoch}).status_code == 204
            elapsed = time.time() - began
            print(f"audio_s={seconds:.2f} fetch_s={elapsed:.2f}")
            assert elapsed < seconds, "synthesis slower than real time"
            f = c.post(f"/documents/{doc}/flags", json={"mode": "hotkey", "seq": start + 10})
            assert f.status_code == 201, f.text
    finally:
        proc.terminate()
        proc.wait(timeout=20)
        log.close()
