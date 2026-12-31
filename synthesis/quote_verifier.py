import unicodedata

QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).translate(QUOTES).split())


def verify_quote(quote: str, source: str) -> bool:
    value = normalized(quote)
    return bool(value) and value in normalized(source)
