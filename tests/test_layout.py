import pymupdf
import pytest

from test_v01 import ROOT


def texts(doc):
    from ingestion.ingest import build_sentences
    from ingestion.pdf_parser import parse_pdf

    found, _ = build_sentences(parse_pdf(doc.tobytes()), 1)
    return [s.raw_text for s in found]


def body(page, number):
    for i in range(12):
        page.insert_text((60, 200 + i * 20), f"Page {number} line {i} has plain ordinary words here.")


def test_header_row_with_page_number_is_removed():
    doc = pymupdf.open()
    names = ("Transformer design", "Stages of building", "Using large datasets")
    for n in range(6):
        page = doc.new_page(width=595, height=842)
        page.insert_text((140, 45), f"1.{n // 2 + 1}")
        page.insert_text((180, 45), names[n // 2])
        page.insert_text((530, 45), str(n + 3))
        body(page, n)
    found = " ".join(texts(doc))
    assert not any(name in found for name in names), found


def test_lone_page_number_above_the_bottom_edge_is_removed():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    body(page, 0)
    page.insert_text((295, 765), "1")
    found = texts(doc)
    assert "1" not in found and not found[-1].endswith(" 1"), found[-1]


def test_first_body_line_near_the_top_is_kept():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 90), "The year was 2017 when this design appeared.")
    body(page, 0)
    assert "The year was 2017 when this design appeared." in texts(doc)


def test_drawn_bullets_start_new_items():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for y, line in ((100, "First point without a stop"), (130, "Second point without a stop")):
        page.draw_rect(pymupdf.Rect(48, y - 7, 52, y - 3), color=(0, 0, 0), fill=(0, 0, 0))
        page.insert_text((60, y), line)
    body(page, 0)
    found = texts(doc)
    assert "First point without a stop" in found and "Second point without a stop" in found, found


@pytest.mark.parametrize("mark", ["\uf0a7", "\uf0b7", "\u27a2", "\u2756"])
def test_symbol_bullets_start_new_items(mark):
    from ingestion.ingest import build_sentences
    from storage.models import Block, ParsedDoc

    lines = ["This chapter covers", f"{mark} First point", f"{mark} Second point"]
    parsed = ParsedDoc("t", "pdf", "h", [Block(1, "para", line, None) for line in lines], [], {1: "1"})
    found, _ = build_sentences(parsed, 1)
    assert len(found) == 3, [s.raw_text for s in found]
    assert all(mark not in s.tts_text for s in found)
