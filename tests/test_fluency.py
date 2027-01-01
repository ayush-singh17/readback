import pymupdf

from test_v01 import ROOT


def sentences(draw):
    from ingestion.ingest import build_sentences
    from ingestion.pdf_parser import parse_pdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw(page)
    for i in range(12):
        page.insert_text((60, 500 + i * 16), f"Filler line {i} has plain ordinary words here.")
    found, _ = build_sentences(parse_pdf(doc.tobytes()), 1)
    return [s.raw_text for s in found]


def test_two_line_title_is_one_sentence():
    def draw(page):
        page.insert_text((60, 100), "Observing common", fontsize=24)
        page.insert_text((60, 128), "garden birds", fontsize=24)

    assert "Observing common garden birds" in sentences(draw)


def test_sentence_split_across_blocks_is_rejoined():
    def draw(page):
        page.insert_text((60, 150), "The new pumps brought a better supply of")
        page.insert_text((60, 200), "clean water to every house.")

    assert "The new pumps brought a better supply of clean water to every house." in sentences(draw)


def test_different_headings_stay_apart():
    def draw(page):
        page.insert_text((60, 100), "Observing birds", fontsize=24)
        page.insert_text((60, 160), "Stages of nesting", fontsize=16)

    found = sentences(draw)
    assert "Observing birds" in found and "Stages of nesting" in found, found
