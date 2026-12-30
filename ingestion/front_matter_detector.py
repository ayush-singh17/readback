import re
from collections import defaultdict

from storage.models import Block, RawHeading

START = re.compile(r"^\s*((introduction|chapter\s+(1|one|i))\b|1\.?(\s|$))", re.IGNORECASE)
FRONT = re.compile(
    r"\b(isbn|all rights reserved|copyright)\b|©|^\s*((table of )?contents|dedication|acknowledgements?)\b",
    re.IGNORECASE | re.MULTILINE,
)


def detect_front_matter(blocks: list[Block], toc: list[RawHeading]) -> int:
    pages = defaultdict(list)
    for block in blocks:
        pages[block.page].append(block.text)
    count = max(pages, default=0)
    for heading in toc:
        if 1 <= heading.page <= count and START.match(heading.title):
            return heading.page
    for page in range(1, min(30, max(5, int(count * 0.15))) + 1):
        text = "\n".join(pages[page])
        if START.match(text):
            return page
        if len(text.split()) < 30 or FRONT.search(text):
            continue
        if len(re.findall(r"^.*\.{2,}\s*\w+\s*$", text, re.MULTILINE)) < 3:
            return page
    return 1
