import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from test_v01 import BASE, ROOT, Env, FakeSynth, fixture_f


class FakeLLM:
    def __init__(self):
        self.calls = []
        self.gate = False
        self.error = None
        self.sleep = False

    def __call__(self, system, user, schema, timeout_s):
        self.calls.append((schema.__name__, system + "\n" + user, timeout_s))
        if self.sleep:
            time.sleep(timeout_s)
            raise RuntimeError("timed out")
        if self.error:
            raise self.error
        answers = {
            "HighlightOut": {"key_seq": 41, "takeaway": "Takeaway-X", "missing_context": "Context-X",
                             "example_quote": "words that are not in the source"},
            "BriefOut": {"central_thesis": "Thesis-X", "key_terms": [], "bridge_links": []},
            "GateOut": {"has_structural_relationship": self.gate,
                        "diagram_type": "flowchart" if self.gate else "none", "justification": "j"},
            "DiagramOut": {"mermaid": "flowchart TD\n A-->B"},
        }
        return schema.model_validate(answers[schema.__name__])

    def kinds(self):
        return [call[0] for call in self.calls]


def open_app(data, llm, **options):
    from fastapi.testclient import TestClient
    from app.server import create_app

    app = create_app(data, synth=FakeSynth(), llm=llm, **options)
    return app, TestClient(app, base_url=BASE)


@pytest.fixture
def make(tmp_path):
    opened = []

    def start(**options):
        llm = FakeLLM()
        options.setdefault("auto_synthesis", False)
        options.setdefault("validate_diagram", lambda source, kind: True)
        app, client = open_app(tmp_path, llm, **options)
        client.__enter__()
        opened.append(client)
        env = Env(client, app, None, None, tmp_path)
        r = env.upload(fixture_f())
        assert r.status_code in (200, 201), r.text
        return env, r.json()["document_id"], llm

    yield start
    for client in opened:
        client.__exit__(None, None, None)


def hear(env, doc, *ranges):
    for seqs in ranges:
        env.play(doc, env.seek(doc, seqs[0]), *seqs)


def run(env, doc, llm, flush, validate=lambda source, kind: True):
    from storage.db import Database
    from synthesis.batch_scheduler import run_pending

    run_pending(Database(env.data / "compiler.db"), llm, doc, flush=flush, validate=validate)


def batches(env):
    found = {}
    for batch, page in env.rows("select batch_id, page from batch_pages order by page"):
        found.setdefault(batch, []).append(page)
    return sorted(found.values())


def export(env, doc, kind="md"):
    return env.c.post(f"/documents/{doc}/export", json={"format": kind})


def wait_for(check, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("timed out")


def test_13_batch_sizes(make):
    env, doc, llm = make()
    hear(env, doc, range(20, 120))
    run(env, doc, llm, False)
    assert batches(env) == [list(range(3, 9)), list(range(9, 13))]
    assert env.rows("select distinct status from batches") == [("done",)]


def test_14_heard_threshold(make):
    env, doc, llm = make()
    hear(env, doc, range(20, 70), range(70, 77))
    env.play(doc, env.seek(doc, 70), 70, 71, 70, 71, 70)
    run(env, doc, llm, False)
    assert llm.calls == []


def test_15_skim_gap(make):
    env, doc, llm = make()
    hear(env, doc, range(20, 40), range(90, 110))
    run(env, doc, llm, True)
    assert batches(env) == [[3, 4], [10, 11]]
    sent = " ".join(call[1] for call in llm.calls)
    assert not any(f"Page {p} item " in sent for p in range(5, 10))


def flag_42(env, doc):
    hear(env, doc, range(40, 43))
    assert env.flag(doc, 42).status_code == 201


def test_16_grounding(make):
    env, doc, llm = make()
    flag_42(env, doc)
    run(env, doc, llm, True)
    (body,), = env.rows("select body_json from highlights")
    body = json.loads(body)
    assert body["verbatim_quote"] == "Page 5 item 1 describes a calm river."
    assert body["example"] is None


def test_17_llm_down(make):
    env, doc, llm = make()
    flag_42(env, doc)
    llm.error = RuntimeError("down")
    r = export(env, doc)
    assert r.status_code == 200, r.text
    assert "explanation pending" in r.text and "p. 5" in r.text
    assert any(f"Page 5 item {i} " in r.text for i in range(3))
    assert env.rows("select status from flags") == [("failed",)]


def test_18_diagram_gate(make):
    env, doc, llm = make()
    hear(env, doc, range(20, 80))
    run(env, doc, llm, False)
    assert "DiagramOut" not in llm.kinds()
    assert "```mermaid" not in export(env, doc).text


def test_19_bad_diagram(make):
    env, doc, llm = make()
    llm.gate = True
    hear(env, doc, range(20, 80))
    run(env, doc, llm, False, validate=lambda source, kind: False)
    assert env.rows("select status, diagram_mermaid, brief_json is not null from batches") == [("done", None, 1)]


def test_20_recovery_after_restart(make):
    env, doc, llm = make()
    hear(env, doc, range(20, 80))
    run(env, doc, llm, False)
    with __import__("sqlite3").connect(env.data / "compiler.db") as con:
        con.execute("update batches set status='running', brief_json=null")
    fresh = FakeLLM()
    app, client = open_app(env.data, fresh)
    with client:
        second = Env(client, app, None, None, env.data)
        wait_for(lambda: second.rows("select status from batches") == [("done",)])
        assert export(second, doc).text.count("Thesis-X") == 1


def test_pending_batch_with_claimed_pages_is_resumed(make):
    env, doc, llm = make()
    hear(env, doc, range(20, 80))
    run(env, doc, llm, False)
    with __import__("sqlite3").connect(env.data / "compiler.db") as con:
        con.execute("update batches set status='pending', brief_json=null")
    run(env, doc, llm, False)
    assert env.rows("select status, brief_json is not null from batches") == [("done", 1)]


@pytest.mark.parametrize("overflow,attempts", [(False, 3), (True, 1)])
def test_attempts(make, overflow, attempts):
    from synthesis.llm_client import ContextOverflow, LLMError

    env, doc, llm = make()
    flag_42(env, doc)
    llm.error = ContextOverflow("too long") if overflow else LLMError("bad json")
    run(env, doc, llm, True)
    assert llm.kinds().count("HighlightOut") == attempts
    assert env.rows("select status from flags") == [("failed",)]


def test_last_sentence_starts_the_flush(make):
    env, doc, llm = make(auto_synthesis=True)
    hear(env, doc, range(190, 200))
    wait_for(lambda: env.rows("select status from batches") == [("done",)])


def test_nothing_to_export(make):
    env, doc, llm = make()
    r = export(env, doc)
    assert r.status_code == 409 and r.json()["code"] == "EMPTY", r.text


def test_30_merge_split():
    from storage.models import Flag
    from synthesis.batch_scheduler import merge_flags

    flags = [Flag(i, "d", a, b, "selection", "pending") for i, (a, b) in enumerate([(0, 11), (10, 19), (18, 29)], 1)]
    assert merge_flags(flags) == [(0, 19, [1, 2]), (18, 29, [3])]


def test_31_ollama_request():
    from synthesis.llm_client import make_ollama_llm
    from synthesis.schemas import HighlightOut

    seen = []

    def reply(request):
        seen.append(request)
        content = json.dumps({"key_seq": 1, "takeaway": "t", "missing_context": "m", "example_quote": None})
        return httpx.Response(200, json={"message": {"content": content}, "done": True, "done_reason": "stop"})

    out = make_ollama_llm("m", httpx.MockTransport(reply))("s", "u", HighlightOut, 5.0)
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/api/chat" and out.key_seq == 1
    assert body["truncate"] is False and body["shift"] is False
    assert body["options"]["num_ctx"] == 16384
    assert body["options"]["temperature"] == 0 and body["options"]["seed"] == 0
    assert isinstance(body["format"], dict)


def test_32_export_budget(make):
    env, doc, llm = make(export_budget_s=1)
    flag_42(env, doc)
    r = env.c.post(f"/documents/{doc}/flags", json={"mode": "selection", "start_seq": 150, "end_seq": 151})
    assert r.status_code == 201, r.text
    llm.sleep = True
    began = time.time()
    r = export(env, doc)
    assert r.status_code == 200 and time.time() - began < 3, r.text
    assert r.text.count("explanation pending") == 2
    assert env.rows("select distinct status from flags") == [("pending",)]


def test_e2e_real_model(tmp_path):
    assert os.environ.get("LLM_MODEL"), "set LLM_MODEL to an installed Ollama model"
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", 8765)) != 0, "port 8765 is busy"
    log = (tmp_path / "server.log").open("w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.server", "--fake-tts"], cwd=ROOT,
        env=dict(os.environ, CC_DATA_DIR=str(tmp_path)), stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        with httpx.Client(base_url=BASE, timeout=600, trust_env=False) as c:
            def up():
                try:
                    return c.get("/ui/dev.html").status_code == 200
                except httpx.TransportError:
                    return False

            wait_for(up, 60)
            env = Env(c, None, None, None, tmp_path)
            doc = env.upload(fixture_f()).json()["document_id"]
            hear(env, doc, range(20, 40))
            assert env.flag(doc, 39).status_code == 201
            began = time.time()
            md = export(env, doc)
            assert md.status_code == 200, md.text
            assert "explanation pending" not in md.text, md.text
            pdf = export(env, doc, "pdf")
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF"), pdf.text[:200]
            print(f"export_s={time.time() - began:.1f}")
    finally:
        proc.terminate()
        proc.wait(timeout=20)
        log.close()
