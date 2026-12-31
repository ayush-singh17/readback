import json
from collections import defaultdict

from storage.db import one
from storage.models import ExportModel, ExportSection, Highlight, page_reference
from synthesis.quote_verifier import without_repetitions
from synthesis.schemas import BriefOut


def build_export_model(db, doc_id: str) -> ExportModel:
    con = db.connection
    with con:
        con.execute("BEGIN")
        title = one(con, "SELECT title FROM documents WHERE id=?", doc_id)["title"]
        labels = dict(con.execute("SELECT number,label FROM pages WHERE doc_id=?", (doc_id,)))
        membership = dict(con.execute("SELECT page,batch_id FROM batch_pages WHERE doc_id=?", (doc_id,)))
        highlights = defaultdict(list)
        rows = con.execute(
            """SELECT h.body_json,s.page FROM highlights h JOIN sentences s
               ON s.doc_id=h.doc_id AND s.seq=h.end_seq WHERE h.doc_id=?""",
            (doc_id,),
        )
        for body, page in rows:
            highlights[membership.get(page)].append(without_repetitions(Highlight(**json.loads(body))))
        flags = con.execute(
            "SELECT start_seq,end_seq FROM flags WHERE doc_id=? AND highlight_id IS NULL", (doc_id,)
        )
        for start, end in flags:
            excerpt = con.execute(
                "SELECT page,raw_text FROM sentences WHERE doc_id=? AND seq BETWEEN ? AND ? ORDER BY seq",
                (doc_id, start, end),
            ).fetchall()
            ref = page_reference(labels[excerpt[0][0]], labels[excerpt[-1][0]])
            quote = " ".join(text for page, text in excerpt)
            highlights[membership.get(excerpt[-1][0])].append(
                Highlight(start, end, quote, ref, None, None, None)
            )
        for entries in highlights.values():
            entries.sort(key=lambda h: (h.start_seq, h.end_seq))
        sections = []
        batches = con.execute(
            """SELECT b.id,min(p.page),max(p.page),b.brief_json,b.diagram_mermaid
               FROM batches b JOIN batch_pages p ON b.id=p.batch_id
               WHERE b.doc_id=? GROUP BY b.id ORDER BY min(p.page)""",
            (doc_id,),
        )
        for batch, start, end, brief, diagram in batches:
            sections.append(
                ExportSection(
                    start,
                    end,
                    BriefOut.model_validate_json(brief) if brief else None,
                    diagram,
                    highlights[batch],
                    page_reference(labels[start], labels[end]),
                )
            )
    return ExportModel(doc_id, title, sections, highlights[None])


def highlight_content(highlights, links):
    for highlight in highlights:
        yield "heading", highlight.page_ref
        yield "quote", highlight.verbatim_quote
        if highlight.takeaway is None:
            yield "pending", "explanation pending"
            continue
        yield "text", highlight.takeaway
        if highlight.missing_context:
            yield "text", "Context — " + highlight.missing_context
        if highlight.example:
            yield "quote", highlight.example
        for link in links:
            if link.flag_start_seq == highlight.start_seq:
                yield "text", "Connection — " + link.link


def content(model):
    yield "title", model.title
    for section in model.sections:
        yield "section", section.page_ref or page_reference(section.page_start, section.page_end)
        brief = section.brief
        if brief:
            yield "text", brief.central_thesis
            if brief.key_terms:
                yield "heading", "Key terms"
                for term in brief.key_terms:
                    yield "term", f"{term.term} — {term.definition}"
        else:
            yield "pending", "brief pending"
        if section.diagram_mermaid:
            yield "diagram", section.diagram_mermaid
        yield from highlight_content(section.highlights, brief.bridge_links if brief else [])
    if model.other_highlights:
        yield "section", "Other highlights"
        yield from highlight_content(model.other_highlights, [])
