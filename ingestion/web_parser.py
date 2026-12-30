import hashlib
from xml.etree import ElementTree

import trafilatura

from config import MIN_ARTICLE_WORDS, WEB_PAGE_WORDS
from ingestion.errors import IngestError
from ingestion.segmenter import split_sentences
from storage.models import Block, ParsedDoc


def parse_web(html: str, url: str) -> ParsedDoc:
    tree = trafilatura.load_html(html)
    if tree is None:
        raise IngestError("NO_ARTICLE")
    for node in tree.iter("pre"):
        if node.find("code") is None:
            node.tag = "code"
    xml = trafilatura.extract(
        tree,
        url=url,
        output_format="xml",
        with_metadata=True,
        include_comments=False,
        include_formatting=True,
    )
    if not xml:
        raise IngestError("NO_ARTICLE")
    doc = ElementTree.fromstring(xml)
    page, words, total = 1, 0, 0
    blocks = []
    for node in doc.findall("./main/*"):
        text = "".join(node.itertext()).strip()
        if not text:
            continue
        kind = {"head": "heading", "code": "code"}.get(node.tag, "para")
        level = None
        if kind == "heading":
            rank = node.get("rend", "h1").lstrip("h")
            level = int(rank) if rank.isdigit() else 1
        pieces = split_sentences(text) if kind == "para" else [text]
        paragraph = []
        for piece in pieces:
            size = len(piece.split())
            if words and words + size > WEB_PAGE_WORDS:
                if paragraph:
                    blocks.append(Block(page, kind, " ".join(paragraph), level))
                    paragraph = []
                page += 1
                words = 0
            paragraph.append(piece)
            words += size
            total += size
        if paragraph:
            blocks.append(Block(page, kind, " ".join(paragraph), level))
    if total < MIN_ARTICLE_WORDS:
        raise IngestError("NO_ARTICLE")
    content = "\n".join(block.text for block in blocks)
    digest = hashlib.sha256(content.encode()).hexdigest()
    labels = {n: str(n) for n in range(1, page + 1)}
    return ParsedDoc(doc.get("title") or url, "web", digest, blocks, [], labels)
