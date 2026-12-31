from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, TypeVar

from pydantic import BaseModel

from synthesis.schemas import BriefOut

SourceType = Literal["pdf", "web"]
Synth = Callable[[str], bytes]


@dataclass(frozen=True)
class Block:
    page: int
    kind: Literal["heading", "para", "code"]
    text: str
    level: int | None = None
    is_list_item: bool = False
    is_caption: bool = False


@dataclass(frozen=True)
class RawHeading:
    level: int
    title: str
    page: int


@dataclass(frozen=True)
class ParsedDoc:
    title: str
    source_type: SourceType
    content_hash: str
    blocks: list[Block]
    toc: list[RawHeading]
    page_labels: dict[int, str]


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    source_type: SourceType
    source: str
    default_start_seq: int
    created_at: str


@dataclass(frozen=True)
class Heading:
    level: int
    title: str
    start_seq: int


@dataclass(frozen=True)
class Sentence:
    doc_id: str
    seq: int
    page: int
    paragraph: int
    page_kind: Literal["front_matter", "body"]
    raw_text: str
    tts_text: str
    page_label: str | None = None


@dataclass(frozen=True)
class Flag:
    id: int
    doc_id: str
    start_seq: int
    end_seq: int
    mode: Literal["hotkey", "selection"]
    status: Literal["pending", "done", "failed"]


@dataclass(frozen=True)
class Highlight:
    start_seq: int
    end_seq: int
    verbatim_quote: str
    page_ref: str
    takeaway: str | None
    missing_context: str | None
    example: str | None


@dataclass(frozen=True)
class ExportSection:
    page_start: int
    page_end: int
    brief: BriefOut | None
    diagram_mermaid: str | None
    highlights: list[Highlight]
    page_ref: str = ""


@dataclass(frozen=True)
class ExportModel:
    document_id: str
    title: str
    sections: list[ExportSection]
    other_highlights: list[Highlight]


M = TypeVar("M", bound=BaseModel)
LLM = Callable[[str, str, type[M], float], M]
Ask = Callable[[str, str, type[M]], M]
DiagramValidator = Callable[[str, str], bool]


def page_reference(first, last):
    return f"p. {first}" if first == last else f"p. {first} – p. {last}"
