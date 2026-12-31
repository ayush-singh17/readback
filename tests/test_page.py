import pymupdf
import pytest

from test_v01 import ROOT

FIRST = "High-level explanations of the fundamental concepts behind large language models (LLMs)"
SECOND = "Insights into the transformer architecture from which LLMs are derived"


def texts(doc):
    from ingestion.ingest import build_sentences
    from ingestion.pdf_parser import parse_pdf

    found, _ = build_sentences(parse_pdf(doc.tobytes()), 1)
    return [s.raw_text for s in found]


def body(page, top, count, tag):
    for i in range(count):
        page.insert_text((110, top + i * 15), f"{tag} line {i} has ordinary words in it here.",
                         fontname="tiro", fontsize=10.5)


@pytest.mark.parametrize("size,step", [(10.5, 14), (10.5, 22), (12.5, 16), (12.5, 24)])
def test_wrapped_list_items_stay_whole(size, step):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 150
    for item in (FIRST, SECOND):
        words = item.split()
        page.draw_rect(pymupdf.Rect(78, y - 7, 82, y - 3), color=(0, 0, 0), fill=(0, 0, 0))
        page.insert_text((90, y), " ".join(words[:5]), fontsize=size)
        page.insert_text((90, y + step), " ".join(words[5:]), fontsize=size)
        y += step * 2 + 10
    page.insert_text((110, 420), "Large language models are deep neural networks.", fontname="tiro", fontsize=10.5)
    body(page, 440, 14, "Body")
    found = texts(doc)
    assert FIRST in found and SECOND in found, found[:6]
    assert "Large language models are deep neural networks." in found, found[:8]


def figure_page(caption):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    body(page, 90, 8, "Before")
    page.insert_text((230, 235), "Creates plausible text given a partial input", fontname="hebo", fontsize=10)
    page.draw_bezier((300, 240), (300, 255), (340, 250), (335, 268), color=(0, 0, 0))
    for x, label in ((60, "TEXT COMPLETION"), (200, "Breakfast is the"), (390, "most important meal")):
        page.insert_text((x, 290), label, fontsize=10)
    page.draw_rect(pymupdf.Rect(190, 272, 320, 300), color=None, fill=(0.85, 0.9, 0.9))
    page.draw_rect(pymupdf.Rect(380, 272, 530, 300), color=None, fill=(0.85, 0.9, 0.9))
    page.draw_line((170, 265), (170, 340), color=(0, 0, 0))
    page.draw_bezier((260, 310), (275, 325), (245, 335), (255, 345), color=(0, 0, 0))
    page.insert_text((190, 358), "Completes a task given a few examples", fontname="hebo", fontsize=10)
    if caption:
        page.insert_text((110, 390), caption, fontname="hebo", fontsize=10)
    body(page, 420, 16, "After")
    return doc


def test_figure_labels_are_skipped_and_caption_is_read():
    caption = "Figure 1.6 Examples of completion tasks"
    found = texts(figure_page(caption))
    joined = " ".join(found)
    for label in ("Creates plausible", "TEXT COMPLETION", "Breakfast", "most important", "Completes a task"):
        assert label not in joined, label
    assert caption in found, found
    assert "Before line 7" in joined and "After line 0" in joined


def test_boxed_text_without_a_figure_caption_is_kept():
    joined = " ".join(texts(figure_page(None)))
    assert "Breakfast is the" in joined and "Completes a task" in joined, joined
