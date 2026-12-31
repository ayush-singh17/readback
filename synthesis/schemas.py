from typing import Literal

from pydantic import BaseModel, ConfigDict


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class HighlightOut(Output):
    key_seq: int
    takeaway: str
    missing_context: str
    example_quote: str | None


class KeyTerm(Output):
    term: str
    definition: str


class BridgeLink(Output):
    flag_start_seq: int
    link: str


class BriefOut(Output):
    central_thesis: str
    key_terms: list[KeyTerm]
    bridge_links: list[BridgeLink]


class GateOut(Output):
    has_structural_relationship: bool
    diagram_type: Literal["flowchart", "mindmap", "none"]
    justification: str


class DiagramOut(Output):
    mermaid: str
