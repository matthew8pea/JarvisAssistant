import re


def normalize_text(text: str) -> str:
    """Lowercase, drop punctuation, and collapse whitespace for matching."""
    lowered = text.strip().lower().replace("’", "'").replace("'", "")
    lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
    return " ".join(lowered.split())


def contains_phrase(text: str, phrase: str) -> bool:
    norm = normalize_text(text)
    target = normalize_text(phrase)
    if not target:
        return False
    return re.search(rf"\b{re.escape(target)}\b", norm) is not None


def strip_phrase(text: str, phrase: str) -> str:
    """Remove the first whole-phrase occurrence and return normalized leftovers."""
    norm = normalize_text(text)
    target = normalize_text(phrase)
    if not target:
        return norm
    stripped = re.sub(rf"\b{re.escape(target)}\b", " ", norm, count=1)
    return " ".join(stripped.split())
