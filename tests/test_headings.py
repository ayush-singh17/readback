import pymupdf

from test_v01 import ROOT

TITLE = "Chapter 1. Introduction to Building AI Applications with Foundation Models"


def sentences(draw, toc=None):
    from ingestion.ingest import build_sentences
    from ingestion.pdf_parser import parse_pdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw(page)
    for i in range(12):
        page.insert_text((60, 500 + i * 16), f"Filler line {i} has plain ordinary words here.")
    if toc:
        doc.set_toc(toc)
    found, _ = build_sentences(parse_pdf(doc.tobytes()), 1)
    return [s.raw_text for s in found]


def title(page):
    page.insert_text((60, 100), "Chapter 1. Introduction to Building AI", fontsize=22)
    page.insert_text((60, 128), "Applications with Foundation Models", fontsize=22)


def test_heading_is_never_split_without_toc():
    assert TITLE in sentences(title)


def test_heading_is_never_split_with_toc():
    assert TITLE in sentences(title, [[1, "Chapter 1", 1]])


def test_paragraph_breaks_at_full_stops_only():
    def draw(page):
        page.insert_text((60, 150), "One idea ends here. Another one, e.g. this, is built on")
        page.insert_text((60, 200), "GPT models and others.")

    found = sentences(draw)
    assert "One idea ends here." in found, found
    assert "Another one, e.g. this, is built on GPT models and others." in found, found


def test_bullets_stay_apart():
    def draw(page):
        page.insert_text((60, 150), "\u00b7 First point without a stop")
        page.insert_text((60, 200), "\u00b7 Second point without a stop")

    found = sentences(draw)
    assert not any("First point" in s and "Second point" in s for s in found), found
