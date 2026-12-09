"""Extract the ordered ingredient occurrences from a Russian product label."""

import re


class InvalidCompositionError(ValueError):
    """The input does not contain a valid composition area."""


_START = re.compile(r"\bсостав(?:\s+продукта)?\b")
_END = re.compile(
    r"\b(?:пищевая\s+ценность|энергетическая\s+ценность|изготовитель|"
    r"производитель|гост|ту|срок\s+годности|условия\s+хранения)\b"
)
_ADDITIVE = re.compile(r"\b[eе][\s-]*([0-9]{3,4})([a-zасе]?)\b")
_SUFFIXES = str.maketrans("асе", "ace")


def _normalize_additive(match: re.Match) -> str:
    number, suffix = match.groups()
    return "e" + number + suffix.translate(_SUFFIXES)


def parse_ingredients(text: str) -> list[str]:
    if not isinstance(text, str) or len(text) > 5000:
        raise InvalidCompositionError

    text = text.lower().replace("ё", "е")
    start = _START.search(text)
    if start:
        text = text[start.end():]
    text = _END.split(text, maxsplit=1)[0]
    text = _ADDITIVE.sub(_normalize_additive, text)
    cleaned = "".join(
        char if char.isalnum() or char in ",()-" else " " for char in text
    )
    cleaned = " ".join(cleaned.split()).strip(" ,")
    if len(cleaned) < 3:
        raise InvalidCompositionError

    ingredients = []
    depth = 0
    start_index = 0
    for index, char in enumerate(cleaned):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            entry = cleaned[start_index:index].strip()
            if entry:
                ingredients.append(entry)
            start_index = index + 1
    last_entry = cleaned[start_index:].strip()
    if last_entry:
        ingredients.append(last_entry)
    return ingredients


def normalize_catalog_name(name: str) -> str:
    """Return the single stable lookup key for an imported ingredient name."""
    entries = parse_ingredients(name)
    if len(entries) != 1 or parse_ingredients(entries[0]) != entries:
        raise InvalidCompositionError
    return entries[0]
