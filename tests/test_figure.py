import pymupdf

from test_v01 import ROOT


def test_body_sentence_starting_with_figure_is_not_a_caption():
    from ingestion.pdf_parser import parse_pdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    def body(top, count, tag):
        for i in range(count):
            page.insert_text((110, top + i * 15), f"{tag} line {i} has ordinary words in it here.",
                             fontname="tiro", fontsize=10.5)

    body(90, 6, "Before")
    page.draw_rect(pymupdf.Rect(100, 200, 480, 290), color=None, fill=(0.95, 0.95, 0.9))
    for i in range(4):
        page.insert_text((120, 220 + i * 18), f"Sidebar note {i} explains something useful.", fontsize=10)
    page.insert_text((110, 320), "Figure 1.4 shows the overall design of the system.", fontname="tiro", fontsize=10.5)
    body(335, 20, "After")
    found = " ".join(block.text for block in parse_pdf(doc.tobytes()).blocks)
    assert all(f"Sidebar note {i}" in found for i in range(4)), found
