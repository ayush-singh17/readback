import re

from storage.models import Ask, DiagramValidator, Sentence
from synthesis.llm_client import DATA_RULE, source_data
from synthesis.schemas import BriefOut, DiagramOut, GateOut


def valid_source(source: str, kind: str) -> bool:
    return (
        kind in ("flowchart", "mindmap")
        and bool(re.match(rf"^{kind}\b", source.strip()))
        and not re.search(r"%%\{|\x60\x60\x60|^\s*(?:click\b|---)", source, re.MULTILINE | re.IGNORECASE)
    )


def diagram_pass(
    ask: Ask, sentences: list[Sentence], brief: BriefOut, validate: DiagramValidator
) -> str | None:
    data = source_data(sentences, brief=brief.model_dump())
    gate = ask(
        DATA_RULE + " Decide whether a diagram would clarify an explicit process (flowchart) or "
        "hierarchy (mindmap). For ordinary prose or repetition choose none. Justify briefly.",
        data,
        GateOut,
    )
    kind = gate.diagram_type
    if not gate.has_structural_relationship or kind == "none":
        return None
    source = ask(
        DATA_RULE + f" Produce a compact Mermaid {kind} starting with {kind}. Use plain labels, "
        "no directives, actions, URLs or Markdown fences.",
        data,
        DiagramOut,
    ).mermaid.strip()
    if not valid_source(source, kind):
        return None
    return source if validate(source, kind) else None
