from storage.models import Ask, Highlight, Sentence
from synthesis.llm_client import DATA_RULE, source_data
from synthesis.schemas import BriefOut


def brief_pass(ask: Ask, sentences: list[Sentence], highlights: list[Highlight]) -> BriefOut:
    flags = {h.start_seq: h.verbatim_quote for h in highlights}
    brief = ask(
        DATA_RULE + " Write a short central thesis of the passage, define the key terms, and explain how "
        "each supplied flag relates to the thesis. Use only supplied flag_start_seq values in bridge_links. "
        "Use empty lists when appropriate.",
        source_data(sentences, flags_by_start_seq=flags),
        BriefOut,
    )
    return brief.model_copy(
        update={"bridge_links": [b for b in brief.bridge_links if b.flag_start_seq in flags]}
    )
