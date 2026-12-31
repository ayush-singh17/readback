import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from statistics import median
from threading import Lock

import pymupdf

from config import MAX_BULLET_PT, MIN_PDF_WORDS, PDF_NUMBER_MARGIN, PDF_RUNNING_MARGIN
from ingestion.errors import IngestError
from ingestion.segmenter import BULLET, LIST_MARKER
from storage.models import Block, ParsedDoc, RawHeading

PDF_LOCK = Lock()
FIGURE = re.compile(r"^Figure\s*\d+", re.IGNORECASE)
ROMAN = re.compile(r"M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")


def starts_figure_label(text):
    return text.casefold() == "figure" or bool(FIGURE.match(text))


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


@dataclass(frozen=True, slots=True)
class TextLine:
    text: str
    font: str
    size: float
    style: int
    edge_key: str | None
    bullet: bool
    box: pymupdf.Rect
    block: int
    row_sizes: tuple[float, ...] = ()

    @property
    def center(self):
        return (self.box.y0 + self.box.y1) / 2

    def is_figure_caption(self, body_font):
        return (self.font, self.size) != body_font and bool(FIGURE.match(self.text))

    def continues_caption(self, previous, body_font):
        return (
            (self.font, self.size) != body_font
            and not self.is_figure_caption(body_font)
            and not self.bullet
            and (
                self.block == previous.block or self.size == previous.size or self.size in previous.row_sizes
            )
            and self.center > previous.center
            and self.box.y0 - previous.box.y1 < previous.box.height
            and self.box.x0 < previous.box.x1
            and previous.box.x0 < self.box.x1
        )

    def continues_item(self, first, previous):
        return (
            self.size == first.size
            and 0 <= self.box.x0 - first.box.x0 <= 3 * first.size
            and self.center > previous.center
            and self.box.y0 - previous.box.y1 < previous.box.height
        )


def is_page_number(text):
    value = unicodedata.normalize("NFKC", text).upper()
    return value.isdecimal() or bool(value and ROMAN.fullmatch(value))


def filled_bullets(drawings):
    for path in drawings:
        if path.get("fill") is None or not path.get("fill_opacity", 1):
            continue
        rect = path["rect"]
        if 0 < rect.width <= MAX_BULLET_PT and 0 < rect.height <= MAX_BULLET_PT:
            yield rect


def has_bullet_left(box, shapes):
    return any(
        0 <= box.x0 - shape.x1 <= box.height and box.y0 <= (shape.y0 + shape.y1) / 2 <= box.y1
        for shape in shapes
    )


def page_lines(page, drawings, repeats, fonts):
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    shapes = list(filled_bullets(drawings))
    height = page.cropbox.height
    edge_lines = set()
    numbered_rows = []
    lines = []
    for index, item in enumerate(reading_order(page.get_text("dict", flags=flags)["blocks"])):
        for line in item.get("lines", []):
            spans = line["spans"]
            text = "".join(span["text"] for span in spans).strip()
            if not text:
                continue
            for span in spans:
                fonts[span["font"], span["size"]] += len(span["text"].strip())
            if starts_figure_label(text):
                font = next(span for span in spans if span["text"].strip())
            else:
                font = max(spans, key=lambda span: len(span["text"]))
            box = pymupdf.Rect(line["bbox"])
            center = (box.y0 + box.y1) / 2
            distance = min(center, height - center) / height
            key = None
            if distance <= PDF_RUNNING_MARGIN:
                key = re.sub(r"\d+", "#", text)
                edge_lines.add(key)
            margin = distance <= PDF_NUMBER_MARGIN
            if margin and is_page_number(text):
                numbered_rows.append((center, box.height))
            bullet = bool(BULLET.match(text)) or has_bullet_left(box, shapes)
            content = TextLine(text, font["font"], font["size"], font["flags"], key, bullet, box, index)
            lines.append((content, margin))
    repeats.update(edge_lines)
    for line, margin in lines:
        if margin and any(abs(line.center - y) <= max(line.box.height, h) / 2 for y, h in numbered_rows):
            continue
        yield line


def join_caption_rows(lines, body_font):
    rows = list(lines)
    for index, label in enumerate(lines):
        if (label.font, label.size) == body_font or not starts_figure_label(label.text):
            continue
        row = [
            i
            for i, line in enumerate(lines)
            if line.box.x0 > label.box.x0
            and abs(line.center - label.center) <= max(line.box.height, label.box.height) / 2
        ]
        parts = [index]
        for i in sorted(row, key=lambda i: lines[i].box.x0):
            if lines[i].is_figure_caption(body_font):
                break
            parts.append(i)
        if len(parts) == 1:
            continue
        text = " ".join(lines[i].text for i in parts)
        if not FIGURE.match(text):
            continue
        box = pymupdf.Rect(label.box)
        for i in parts:
            box |= lines[i].box
            rows[i] = None
        sizes = tuple(lines[i].size for i in parts[1:])
        rows[min(parts)] = replace(label, text=text, box=box, row_sizes=sizes)
    return [line for line in rows if line is not None]


def join_caption_lines(lines, body_font):
    result = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.is_figure_caption(body_font):
            texts = [line.text]
            while i < len(lines) and lines[i].continues_caption(lines[i - 1], body_font):
                texts.append(lines[i].text)
                i += 1
            line = replace(line, text="\n".join(texts))
        result.append(line)
    return result


def without_figure_labels(lines, graphics, body_font):
    if not graphics:
        return lines
    regions = []
    for caption in lines:
        if not caption.is_figure_caption(body_font):
            continue
        bottom = caption.box.y0
        top = max(
            (line.box.y1 for line in lines if (line.font, line.size) == body_font and line.box.y1 <= bottom),
            default=0,
        )
        if any(y0 < bottom and y1 > top for y0, y1 in graphics):
            regions.append((top, bottom))
    return [
        line
        for line in lines
        if line.is_figure_caption(body_font) or not any(top < line.center < bottom for top, bottom in regions)
    ]


def page_blocks(number, lines, threshold, body_font):
    groups = []
    item = previous = None
    for line in lines:
        if line.is_figure_caption(body_font):
            groups.append((("caption", line.block), [line.text], False))
            item = None
            previous = line
            continue
        marker = bool(LIST_MARKER.match(line.text))
        if item and not line.bullet and not marker and line.continues_item(item, previous):
            groups[-1][1].append(line.text)
            previous = line
            continue
        if line.bullet:
            kind = "para"
        elif line.size >= threshold or (line.style & pymupdf.TEXT_FONT_BOLD and len(line.text) < 80):
            kind = "heading"
        elif line.style & pymupdf.TEXT_FONT_MONOSPACED:
            kind = "code"
        else:
            kind = "para"
        starts_item = line.bullet or (kind == "para" and marker)
        group = (kind, line.size if kind == "heading" else line.block)
        if not groups or groups[-1][0] != group or starts_item or item:
            groups.append((group, [], starts_item))
        groups[-1][1].append(line.text)
        item = line if starts_item else None
        previous = line
    return [make_block(number, kind, texts, is_item) for (kind, _), texts, is_item in groups]


def extract(pdf):
    labels = {}
    pages = []
    repeats = Counter()
    fonts = Counter()
    sizes = []
    for number, page in enumerate(pdf, 1):
        labels[number] = page.get_label() or str(number)
        drawings = page.get_drawings()
        lines = list(page_lines(page, drawings, repeats, fonts))
        graphics = []
        if any(starts_figure_label(line.text) for line in lines):
            graphics = [(path["rect"].y0, path["rect"].y1) for path in drawings]
            graphics.extend((image["bbox"][1], image["bbox"][3]) for image in page.get_image_info())
        pages.append((lines, graphics))
        sizes.extend(line.size for line in lines)
    toc = [RawHeading(*row) for row in pdf.get_toc() if 1 <= row[2] <= len(pdf)]
    threshold = median(sizes) * 1.15 if sizes else 0
    body_font = max(fonts, key=fonts.get) if fonts else None
    blocks = []
    for number, (lines, graphics) in enumerate(pages, 1):
        lines = [line for line in lines if not line.edge_key or repeats[line.edge_key] < 3]
        lines = join_caption_rows(lines, body_font)
        lines = join_caption_lines(lines, body_font)
        lines = without_figure_labels(lines, graphics, body_font)
        blocks.extend(page_blocks(number, lines, threshold, body_font))
    return labels, toc, blocks


def make_block(page, kind, lines, is_item):
    text = "\n".join(lines)
    if kind != "code":
        text = re.sub(r"(?<=\w)-\n(?=[a-z])", "", text)
    if kind == "caption":
        return Block(page, "para", text, is_caption=True)
    if kind == "heading":
        text = " ".join(text.split())
    return Block(page, kind, text, 1 if kind == "heading" else None, is_list_item=is_item)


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
