from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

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


@dataclass(frozen=True)
class Flag:
    id: int
    doc_id: str
    start_seq: int
    end_seq: int
    mode: Literal["hotkey", "selection"]
    status: Literal["pending", "done", "failed"]
