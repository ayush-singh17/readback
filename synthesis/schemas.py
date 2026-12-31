from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class HighlightOut(Output):
    key_seq: int
    takeaway: str = Field(
        description="Explain the flagged passage in 2 to 4 plain sentences using only the source.",
        json_schema_extra={"pattern": r'^[^.!?"\\\r\n\t]+[.!?]( [^.!?"\\\r\n\t]+[.!?]){1,3}$'},
    )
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
