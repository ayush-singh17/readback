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
        page.insert_text((60, 100), "Understanding large", fontsize=24)
        page.insert_text((60, 128), "language models", fontsize=24)

    assert "Understanding large language models" in sentences(draw)


def test_sentence_split_across_blocks_is_rejoined():
    def draw(page):
        page.insert_text((60, 150), "These models ushered in a new era for")
        page.insert_text((60, 200), "natural language processing.")

    assert "These models ushered in a new era for natural language processing." in sentences(draw)


def test_different_headings_stay_apart():
    def draw(page):
        page.insert_text((60, 100), "Understanding models", fontsize=24)
        page.insert_text((60, 160), "Stages of building", fontsize=16)

    found = sentences(draw)
    assert "Understanding models" in found and "Stages of building" in found, found
