import re

from config import MAX_SENTENCE_CHARS

BOUNDARY = re.compile(r"""[.!?]+["'”’)\]]*(?=\s|$)""")
ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|fig|mr|mrs|ms|dr|prof|vs|[a-z])\.$", re.IGNORECASE)


def split_sentences(paragraph: str) -> list[str]:
    text = " ".join(paragraph.split())
    start = 0
    result = []
    for match in BOUNDARY.finditer(text):
        if match.group() == "." and ABBREVIATION.search(text[max(start, match.end() - 8) : match.end()]):
            continue
        result.extend(limit_length(text[start : match.end()].strip()))
        start = match.end()
    result.extend(limit_length(text[start:].strip()))
    return result


def limit_length(text):
    while len(text) > MAX_SENTENCE_CHARS:
        cut = max(text.rfind(c, 0, MAX_SENTENCE_CHARS) for c in ";, ") + 1
        cut = cut or MAX_SENTENCE_CHARS
        yield text[:cut].rstrip()
        text = text[cut:].lstrip()
    if text:
        yield text
