import pymupdf
import pytest

from test_v01 import ROOT

SENTENCE = "However, due to its complexity, we will defer further explanation to chapter 3."
FIRST = "Figure 1.4 A simplified depiction of the original transformer architecture, which is a model for translation."
LAST = "This figure shows the final stage, given the input and a partial sentence, to complete the translation."


def body(page, top, count, tag):
    for i in range(count):
        page.insert_text((110, top + i * 15), f"{tag} line {i} has ordinary words in it here.",
                         fontname="tiro", fontsize=10.5)


def line(page, y, text):
    page.insert_text((110, y), text, fontname="tiro", fontsize=10.5)


def figure(page, top):
    page.draw_rect(pymupdf.Rect(100, top, 480, top + 100), color=(0, 0, 0))
    page.insert_text((150, top + 50), "Encoder", fontsize=12)
    page.insert_text((300, top + 50), "Decoder", fontsize=12)
    caption = [
        "Figure 1.4 A simplified depiction of the original transformer architecture, which is a",
        "model for translation. This figure shows the final stage, given the input and a partial",
        "sentence, to complete the translation.",
    ]
    for i, text in enumerate(caption):
        page.insert_text((60, top + 120 + i * 13), text, fontname="hebo", fontsize=9.5)


def sentences(across_pages):
    from ingestion.ingest import build_sentences
    from ingestion.pdf_parser import parse_pdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    body(page, 90, 20, "Before")
    line(page, 400, "It improves the output. However, due to")
    if across_pages:
        page = doc.new_page(width=595, height=842)
        figure(page, 110)
        top = 400
    else:
        figure(page, 430)
        top = 620
    line(page, top, "its complexity, we will defer further explanation to chapter 3.")
    body(page, top + 15, 8, "After")
    found, _ = build_sentences(parse_pdf(doc.tobytes()), 1)
    return [s.raw_text for s in found]


@pytest.mark.parametrize("across_pages", [False, True], ids=["same_page", "next_page"])
def test_sentence_is_finished_before_the_figure_caption(across_pages):
    found = sentences(across_pages)
    assert SENTENCE in found, found
    start = found.index(SENTENCE)
    assert found[start + 1 : start + 3] == [FIRST, LAST], found[start : start + 4]
    assert found[start + 3].startswith("After line 0"), found[start + 3]
    assert not any("Encoder" in s for s in found)
