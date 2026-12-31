from storage.models import Ask, Highlight, Sentence, page_reference
from synthesis.llm_client import DATA_RULE, source_data
from synthesis.quote_verifier import normalized, verify_quote, without_repetitions
from synthesis.schemas import HighlightOut

INSTRUCTIONS = (
    DATA_RULE + " Choose key_seq from flagged_range. Use nearby source rows for missing_context "
    "and example_quote only if they add information beyond the quote. Otherwise return an empty "
    "string for missing_context and null for example_quote. Copy examples exactly. "
    "In takeaway, explain marked_passage in plain words in 2 to 4 short sentences. "
    "In the first sentence, restate its main point simply. In the second, explain one term "
    "or detail from that passage. Stop when the point is clear. Use only facts stated in the "
    "supplied text. No speculation, analogies, repetition or extra claims. Never copy these instructions."
)


def highlight_pass(ask: Ask, context: list[Sentence], start_seq: int, end_seq: int, mode: str) -> Highlight:
    flagged = [s for s in context if start_seq <= s.seq <= end_seq]
    out = ask(
        INSTRUCTIONS,
        source_data(
            context,
            mode=mode,
            flagged_range=[start_seq, end_seq],
            marked_passage=" ".join(s.raw_text for s in flagged),
        ),
        HighlightOut,
    )
    key = out.key_seq if start_seq <= out.key_seq <= end_seq else end_seq
    selected = flagged if mode == "selection" else [s for s in flagged if s.seq == key]
    source = " ".join(s.raw_text for s in context)
    example = out.example_quote if verify_quote(out.example_quote or "", source) else None

    def clean(value):
        return "" if normalized(INSTRUCTIONS) in normalized(value) else value.strip()

    missing = clean(out.missing_context)
    highlight = Highlight(
        start_seq,
        end_seq,
        " ".join(s.raw_text for s in selected),
        page_reference(
            selected[0].page_label or selected[0].page, selected[-1].page_label or selected[-1].page
        ),
        clean(out.takeaway),
        missing if missing.casefold() not in ("", "null", "none") else None,
        example,
    )
    return without_repetitions(highlight)
