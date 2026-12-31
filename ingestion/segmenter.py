import re

from config import MAX_SENTENCE_CHARS

BOUNDARY = re.compile(r"""[.!?]+["'”’)\]]*(?=\s|$)""")
ABBREVIATION = re.compile(
    r"\b(?:e\.g|i\.e|figs?|eqs?|refs?|mr|mrs|ms|dr|prof|sr|jr|vs|etc|[a-z])\.$", re.IGNORECASE
)
BULLET_SYMBOL = (
    r"[•·‣⁃⁌⁍∙◦●○◉◘■□▪▫◆◇❖►▸▶‧⦿⦾➔➢➤→✓✔★☆"
    r"\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]"
)
BULLET = re.compile(rf"^(?:{BULLET_SYMBOL}|[-–—*](?=\s|$))")
LIST_MARKER = re.compile(rf"{BULLET.pattern}|^(?:\(\d+\)|\d+[.)])(?=\s|$)")


def ends_sentence(text: str) -> bool:
    tail = text.rstrip("\"'”’)]")
    return (
        tail.endswith((".", "?", "!"))
        and not ABBREVIATION.search(tail)
        and not LIST_MARKER.fullmatch(text)
    )


def split_sentences(paragraph: str) -> list[str]:
    text = " ".join(paragraph.split())
    start = 0
    result = []
    for match in BOUNDARY.finditer(text):
        fragment = text[start : match.end()].strip()
        if not ends_sentence(fragment):
            continue
        result.extend(limit_length(fragment))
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
