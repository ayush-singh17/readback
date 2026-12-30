import hashlib
import re
from collections import Counter
from statistics import median
from threading import Lock

import pymupdf

from config import MIN_PDF_WORDS
from ingestion.errors import IngestError
from storage.models import Block, ParsedDoc, RawHeading

PDF_LOCK = Lock()


def reading_order(blocks):
    boxes = [block["bbox"] for block in blocks]
    emitted = set()

    def above(index):
        left, top, right, _ = boxes[index]
        for i, (x0, y0, x1, y1) in enumerate(boxes):
            if i not in emitted and y0 < y1 <= top and max(x0, left) < min(x1, right):
                yield i

    for index in range(len(blocks)):
        if index in emitted:
            continue
        stack = [(index, above(index))]
        while stack:
            current, predecessors = stack[-1]
            earlier = next(predecessors, None)
            if earlier is None:
                stack.pop()
                emitted.add(current)
                yield blocks[current]
            else:
                stack.append((earlier, above(earlier)))


def extract(pdf):
    labels = {}
    paragraphs = []
    repeats = Counter()
    sizes = []
    for number, page in enumerate(pdf, 1):
        labels[number] = page.get_label() or str(number)
        edge_lines = set()
        flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
        for item in reading_order(page.get_text("dict", flags=flags)["blocks"]):
            lines = []
            for line in item.get("lines", []):
                spans = line["spans"]
                text = "".join(span["text"] for span in spans).strip()
                if not text:
                    continue
                font = max(spans, key=lambda span: len(span["text"]))
                sizes.append(font["size"])
                y = (line["bbox"][1] + line["bbox"][3]) / (2 * page.rect.height)
                key = None
                if y <= 0.08 or y >= 0.92:
                    key = re.sub(r"\d+", "#", text)
                    edge_lines.add(key)
                lines.append((text, key, font["size"], font["flags"]))
            paragraphs.append((number, lines))
        repeats.update(edge_lines)
    toc = [RawHeading(*row) for row in pdf.get_toc() if 1 <= row[2] <= len(pdf)]
    threshold = median(sizes) * 1.15 if sizes else 0
    blocks = []
    for number, lines in paragraphs:
        pending = []
        kind = None
        for text, key, size, style in lines:
            if key and repeats[key] >= 3:
                continue
            next_kind = "para"
            if not toc and (size >= threshold or (style & 16 and len(text) < 80)):
                next_kind = "heading"
            elif style & 8:
                next_kind = "code"
            if pending and (kind != next_kind or kind == "heading"):
                blocks.append(make_block(number, kind, pending))
                pending = []
            kind = next_kind
            pending.append(text)
        if pending:
            blocks.append(make_block(number, kind, pending))
    return labels, toc, blocks


def make_block(page, kind, lines):
    text = "\n".join(lines)
    if kind != "code":
        text = re.sub(r"(?<=\w)-\n(?=[a-z])", "", text)
    return Block(page, kind, text, 1 if kind == "heading" else None)


def parse_pdf(data: bytes) -> ParsedDoc:
    if b"%PDF-" not in data[:1024]:
        raise IngestError("UNSUPPORTED")
    with PDF_LOCK:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if pdf.needs_pass:
                    raise IngestError("ENCRYPTED")
                if pdf.is_repaired:
                    raise IngestError("CORRUPT")
                title = pdf.metadata.get("title") or "Untitled PDF"
                labels, toc, blocks = extract(pdf)
        except (ValueError, RuntimeError, pymupdf.FileDataError) as error:
            raise IngestError("CORRUPT") from error
    if sum(len(block.text.split()) for block in blocks) < MIN_PDF_WORDS:
        raise IngestError("NO_TEXT")
    return ParsedDoc(title, "pdf", hashlib.sha256(data).hexdigest(), blocks, toc, labels)
