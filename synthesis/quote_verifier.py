import re
import unicodedata
from dataclasses import replace

from storage.models import Highlight

QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).translate(QUOTES).split())


def verify_quote(quote: str, source: str) -> bool:
    value = normalized(quote)
    return bool(value) and value in normalized(source)


def without_repetitions(highlight: Highlight) -> Highlight:
    def words(text):
        return " ".join(re.findall(r"\w+", normalized(text).casefold()))

    quote = f" {words(highlight.verbatim_quote)} "

    def additional(value):
        tokens = words(value or "")
        return value if tokens and f" {tokens} " not in quote else None

    return replace(
        highlight,
        missing_context=additional(highlight.missing_context),
        example=additional(highlight.example),
    )
