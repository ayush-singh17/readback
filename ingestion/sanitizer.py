import re

from ingestion.segmenter import BULLET

CITATION = re.compile(r"\[\s*\d+(?:\s*[,;–—-]\s*\d+)*\s*\]")
URL = re.compile(r"\b(?:https?://|www\.)[^\s<>]*[^\s<>.,;:!?\])]", re.IGNORECASE)


def sanitize(raw: str, *, is_code: bool = False) -> str:
    if is_code:
        return "Code example skipped."
    text = BULLET.sub("", raw.lstrip())
    text = URL.sub("", CITATION.sub("", text))
    text = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(text.split()))
    return text if any(c.isalnum() for c in text) else ""
