import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

import httpx
import pytest

from test_v01 import BASE, ROOT, fixture_f

UI = ROOT / "ui"


@pytest.fixture(scope="module")
def built():
    assert (UI / "package-lock.json").exists(), "ui/package-lock.json missing"
    npm = shutil.which("npm")
    assert npm, "npm not installed"
    subprocess.run([npm, "ci"], cwd=UI, check=True)
    subprocess.run([npm, "run", "build"], cwd=UI, check=True)


@pytest.fixture
def server(built, tmp_path):
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", 8765)) != 0, "port 8765 is busy"
    log = (tmp_path / "server.log").open("w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.server", "--fake-tts"], cwd=ROOT,
        env=dict(os.environ, CC_DATA_DIR=str(tmp_path), LLM_MODEL="ui-test-missing-model"),
        stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(120):
            assert proc.poll() is None, (tmp_path / "server.log").read_text()
            try:
                httpx.get(BASE + "/", timeout=2, trust_env=False)
                break
            except httpx.TransportError:
                time.sleep(0.25)
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=30)
        log.close()


@pytest.fixture
def reader(server, tmp_path):
    from playwright.sync_api import sync_playwright

    book = tmp_path / "book.pdf"
    book.write_bytes(fixture_f())
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page(accept_downloads=True, viewport={"width": 1280, "height": 900})
        page.set_default_timeout(15000)
        seen, errors = [], []
        page.on("request", lambda r: seen.append((r.method, r.url, r.post_data if "/documents/" in r.url else None)))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE + "/")
        page.locator("input[type=file]").set_input_files(str(book))
        sentence(page, 199).wait_for(state="attached")
        page.wait_for_timeout(800)
        yield page, seen
        assert not errors, errors
        outside = [u for _, u, _ in seen if not u.startswith((BASE, "blob:", "data:"))]
        assert not outside, outside
        browser.close()


def sentence(page, seq):
    return page.locator(f'[data-seq="{seq}"]')


def posts(seen, name):
    return [json.loads(data) for method, url, data in seen if method == "POST" and url.endswith("/" + name)]


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def wait_until_current(page, seq):
    end = time.time() + 15
    while time.time() < end:
        current = page.locator('[aria-current="true"]')
        if current.count() and int(current.first.get_attribute("data-seq")) >= seq:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"playback never reached sentence {seq}")


def start_then_pause(page, seq):
    sentence(page, seq).dblclick()
    wait_until_current(page, seq)
    button(page, "Pause").click()
    page.wait_for_timeout(500)


def test_opens_at_saved_position_without_playing(reader):
    page, seen = reader
    assert sentence(page, 20).get_attribute("aria-current") == "true"
    assert posts(seen, "played") == []
    assert button(page, "Play").is_visible()


def test_21_single_and_double_click(reader):
    page, seen = reader
    before = len(posts(seen, "seek"))
    sentence(page, 50).click()
    page.wait_for_timeout(700)
    assert len(posts(seen, "seek")) == before
    sentence(page, 60).dblclick()
    page.wait_for_timeout(700)
    assert posts(seen, "seek")[before:] == [{"seq": 60}]
    assert page.evaluate("window.getSelection().toString()") == ""
    assert not button(page, "Add to Notes").is_visible()


def test_playback_advances_and_reports_played(reader):
    page, seen = reader
    button(page, "Play").click()
    wait_until_current(page, 23)
    assert [body["seq"] for body in posts(seen, "played")][:3] == [20, 21, 22]
    button(page, "Pause").click()


def test_22_selection_adds_one_flag(reader):
    page, seen = reader
    sentence(page, 50).scroll_into_view_if_needed()
    start, end = (sentence(page, n).evaluate(
        "(e, last) => { const r = [...e.getClientRects()]; const b = last ? r[r.length - 1] : r[0];"
        " return {x: last ? b.right - 2 : b.left + 2, y: b.top + b.height / 2} }", n == 52) for n in (50, 52))
    page.mouse.move(start["x"], start["y"])
    page.mouse.down()
    page.mouse.move(end["x"], end["y"], steps=8)
    page.mouse.up()
    button(page, "Add to Notes").click()
    page.get_by_role("status").filter(has_text="Flag saved").wait_for()
    assert posts(seen, "flags") == [{"mode": "selection", "start_seq": 50, "end_seq": 52}]


def test_23_c_key_flags_only_outside_text_fields(reader):
    page, seen = reader
    start_then_pause(page, 40)
    field = page.get_by_label("Article URL")
    field.click()
    page.keyboard.type("c")
    page.wait_for_timeout(500)
    assert field.input_value() == "c" and posts(seen, "flags") == []
    field.evaluate("e => e.blur()")
    page.keyboard.press("Control+c")
    page.wait_for_timeout(500)
    assert posts(seen, "flags") == []
    page.keyboard.down("c")
    page.keyboard.down("c")
    page.keyboard.up("c")
    page.get_by_role("status").filter(has_text="Flag saved").wait_for()
    assert [f["mode"] for f in posts(seen, "flags")] == ["hotkey"]


def test_export_markdown_from_the_page(reader):
    page, seen = reader
    start_then_pause(page, 40)
    button(page, "Flag").click()
    page.get_by_role("status").filter(has_text="Flag saved").wait_for()
    with page.expect_download(timeout=60000) as download:
        button(page, "Export Markdown").click()
    text = download.value.path().read_text()
    assert re.search(r"Page \d+ item \d+", text), text
    assert button(page, "Export PDF").is_visible()


def test_reload_resumes(reader):
    page, seen = reader
    start_then_pause(page, 90)
    current = page.locator('[aria-current="true"]').get_attribute("data-seq")
    page.reload()
    sentence(page, 199).wait_for(state="attached")
    page.wait_for_timeout(800)
    assert page.locator('[aria-current="true"]').get_attribute("data-seq") == current


def test_dependencies_are_pinned_and_output_is_not_tracked():
    manifest = json.loads((UI / "package.json").read_text())
    deps = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    assert "react" in deps
    loose = {k: v for k, v in deps.items() if not re.fullmatch(r"\d+\.\d+\.\d+", v)}
    assert not loose, loose
    tracked = subprocess.run(["git", "ls-files", "ui"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert not [f for f in tracked.splitlines() if f.startswith(("ui/dist/", "ui/node_modules/"))]
