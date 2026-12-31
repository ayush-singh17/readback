from storage.models import Ask, Highlight, Sentence, page_reference
from synthesis.llm_client import DATA_RULE, source_data
from synthesis.quote_verifier import normalized, verify_quote
from synthesis.schemas import HighlightOut

INSTRUCTIONS = (
    DATA_RULE + " Choose a key_seq within flagged_range. In takeaway, paraphrase the main idea in one "
    "short sentence. In missing_context, give one supporting fact from nearby sentences, or an empty "
    "string if they add nothing. Use null for example_quote unless you find an exact illustrative "
    "excerpt. Never copy these instructions into the notes."
)


def highlight_pass(ask: Ask, context: list[Sentence], start_seq: int, end_seq: int, mode: str) -> Highlight:
    out = ask(
        INSTRUCTIONS,
        source_data(context, flagged_range=[start_seq, end_seq], mode=mode),
        HighlightOut,
    )
    key = out.key_seq if start_seq <= out.key_seq <= end_seq else end_seq
    selected = [s for s in context if start_seq <= s.seq <= end_seq and (mode == "selection" or s.seq == key)]
    source = " ".join(s.raw_text for s in context)
    example = out.example_quote if verify_quote(out.example_quote or "", source) else None

    def clean(value):
        return "" if normalized(INSTRUCTIONS) in normalized(value) else value.strip()

    return Highlight(
        start_seq,
        end_seq,
        " ".join(s.raw_text for s in selected),
        page_reference(
            selected[0].page_label or selected[0].page, selected[-1].page_label or selected[-1].page
        ),
        clean(out.takeaway),
        clean(out.missing_context) or None,
        example,
    )
