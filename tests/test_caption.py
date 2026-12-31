import pymupdf
import pytest

from test_float import FIRST, LAST, SENTENCE, body, line


def figure(page, top, label_first):
    page.draw_rect(pymupdf.Rect(100, top, 480, top + 100), color=(0, 0, 0))
    page.insert_text((150, top + 50), "Encoder", fontsize=12)
    first = [
        ((60, top + 120), "Figure 1.4"),
        ((125, top + 120), "A simplified depiction of the original transformer architecture, which is a"),
    ]
    for point, text in first if label_first else reversed(first):
        page.insert_text(point, text, fontname="hebo", fontsize=9.5)
    rest = [
        "model for translation. This figure shows the final stage, given the input and a partial",
        "sentence, to complete the translation.",
    ]
    for i, text in enumerate(rest):
        page.insert_text((60, top + 133 + i * 13), text, fontname="hebo", fontsize=9.5)


@pytest.mark.parametrize("label_first", [True, False], ids=["label_stored_first", "label_stored_second"])
@pytest.mark.parametrize("across_pages", [False, True], ids=["same_page", "next_page"])
def test_figure_label_stored_apart_from_its_caption(across_pages, label_first):
    from ingestion.ingest import build_sentences
    from ingestion.pdf_parser import parse_pdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    body(page, 90, 20, "Before")
    line(page, 400, "It improves the output. However, due to")
    if across_pages:
        page = doc.new_page(width=595, height=842)
        figure(page, 110, label_first)
        top = 400
    else:
        figure(page, 430, label_first)
        top = 620
    line(page, top, "its complexity, we will defer further explanation to chapter 3.")
    body(page, top + 15, 8, "After")
    found, _ = build_sentences(parse_pdf(doc.tobytes()), 1)
    found = [" ".join(s.raw_text.split()) for s in found]
    assert SENTENCE in found, found
    start = found.index(SENTENCE)
    assert found[start + 1 : start + 3] == [FIRST, LAST], found[start : start + 5]
