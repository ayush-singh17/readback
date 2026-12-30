import httpx
import pymupdf

from test_v01 import ROOT, env


def test_fetch_identifies_itself(env):
    env.net.reply = lambda request: httpx.Response(404)
    env.c.post("/documents", json={"url": "http://public.example/a"})
    agent = env.net.requests[0].headers.get("user-agent", "")
    assert "Readback/" in agent and "github.com/ayush-singh17/readback" in agent, agent


def read(doc):
    from ingestion.pdf_parser import parse_pdf

    return " ".join(block.text for block in parse_pdf(doc.tobytes()).blocks)


def test_box_is_read_where_it_appears():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 100), "Title about large models and how they work today")
    for i in range(6):
        page.insert_text((60, 450 + i * 20), f"Body line {i} explains the subject in more detail here")
    for i in range(3):
        page.insert_text((90, 200 + i * 40), f"Summary point {i} is listed inside the chapter box")
    text = read(doc)
    assert text.index("Title about") < text.index("Summary point 0") < text.index("Body line 0"), text


def test_columns_stay_in_order():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for x, name in ((40, "Left"), (320, "Right")):
        for i in range(8):
            page.insert_text((x, 150 + i * 40), f"{name} column line {i} has some words", fontsize=9)
    text = read(doc)
    assert text.index("Left column line 7") < text.index("Right column line 0"), text


def test_running_head_that_changes_per_chapter():
    doc = pymupdf.open()
    for number in range(12):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 40), f"{number + 1} Running head {("Alpha", "Beta", "Gamma")[number // 4]}")
        for i in range(6):
            page.insert_text((60, 150 + i * 30), f"Page {number} line {i} holds ordinary body words")
    assert "Running head" not in read(doc)


def test_status_stays_visible_while_scrolling():
    html = (ROOT / "ui" / "dev.html").read_text()
    nav = html[html.index("<nav"):html.index("</nav>")]
    assert 'id="status"' in nav or 'id="notice"' in nav
