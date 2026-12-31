from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace

from ingestion.errors import IngestError
from ingestion.fetcher import fetch_url, system_resolve
from ingestion.front_matter_detector import detect_front_matter
from ingestion.pdf_parser import parse_pdf
from ingestion.sanitizer import sanitize
from ingestion.segmenter import LIST_MARKER, ends_sentence, split_sentences
from ingestion.web_parser import parse_web
from storage.models import Document, Heading, Sentence


def continues_paragraph(parsed, body_page, previous, block, first):
    if previous.kind != "para" or block.kind != "para":
        return False
    if previous.is_list_item or block.is_list_item or LIST_MARKER.match(first):
        return False
    if parsed.source_type != "pdf":
        return block.page == previous.page and first[0].islower()
    return block.page == previous.page or (block.page == previous.page + 1 and block.page != body_page)


def build_sentences(parsed, body_page):
    sentences = []
    headings = []
    captions = []

    def append_sentences(block, paragraph, pieces):
        kind = "front_matter" if block.page < body_page else "body"
        for raw in pieces:
            sentences.append(
                Sentence(
                    parsed.content_hash,
                    len(sentences),
                    block.page,
                    paragraph,
                    kind,
                    raw,
                    sanitize(raw, is_code=block.kind == "code"),
                )
            )

    def flush_captions():
        for caption, paragraph, pieces in captions:
            append_sentences(caption, paragraph, pieces)
        captions.clear()

    previous = None
    for paragraph, block in enumerate(parsed.blocks):
        pieces = split_sentences(block.text) if block.kind == "para" else [block.text]
        if not pieces:
            continue
        if block.is_caption:
            captions.append((block, paragraph, pieces))
            continue
        if (
            previous
            and continues_paragraph(parsed, body_page, previous, block, pieces[0])
            and not ends_sentence(sentences[-1].raw_text)
            and sentences[-1].tts_text
            and sanitize(pieces[0])
        ):
            last = sentences.pop()
            if block.page == previous.page and not captions:
                paragraph = last.paragraph
            prefix = last.raw_text
            if prefix.endswith("-") and pieces[0][0].islower():
                prefix = prefix[:-1]
            else:
                prefix += " "
            joined, *overflow = split_sentences(prefix + pieces.pop(0))
            sentences.append(replace(last, raw_text=joined, tts_text=sanitize(joined)))
            pieces = overflow + pieces
        previous = block
        if not pieces:
            continue
        flush_captions()
        if block.kind == "heading":
            headings.append(Heading(block.level or 1, block.text, len(sentences)))
        append_sentences(block, paragraph, pieces)
    flush_captions()
    if parsed.toc:
        detected = {heading.start_seq: i for i, heading in enumerate(headings)}
        pages = defaultdict(list)
        for sentence in sentences:
            pages[sentence.page].append(sentence)
        for entry in parsed.toc:
            page = pages[entry.page]
            if page:
                title = entry.title.strip().casefold()
                match = next((s for s in page if title in s.raw_text.casefold()), None)
                if match and match.seq in detected:
                    index = detected[match.seq]
                    headings[index] = replace(headings[index], level=entry.level)
                else:
                    headings.append(Heading(entry.level, entry.title, (match or page[0]).seq))
        headings.sort(key=lambda heading: heading.start_seq)
    return sentences, headings


def ingest(
    db, *, pdf: bytes | None = None, url: str | None = None, fetch: Callable[[str], str] | None = None
) -> tuple[Document, bool]:
    if pdf is not None and url is None:
        parsed = parse_pdf(pdf)
        body_page = detect_front_matter(parsed.blocks, parsed.toc)
    elif url is not None and pdf is None:
        html = fetch(url) if fetch else fetch_url(url, resolve=system_resolve)
        parsed = parse_web(html, url)
        body_page = 1
    else:
        raise IngestError("UNSUPPORTED")
    sentences, headings = build_sentences(parsed, body_page)
    start = next((s.seq for s in sentences if s.page >= body_page and s.tts_text), None)
    if start is None:
        start = next((s.seq for s in sentences if s.tts_text), None)
    if start is None:
        raise IngestError("NO_TEXT")
    return db.save(parsed, url or "", start, body_page, sentences, headings)
