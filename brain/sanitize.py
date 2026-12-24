import re

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE = re.compile(r"```.*?```", re.DOTALL)
_INLINE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_BULLET = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
_EMPHASIS = re.compile(r"[*_~]+")
_WHITESPACE = re.compile(r"\s+")


def sanitize_for_speech(text: str) -> str:
    """Turn a model reply into a single spoken line. No markdown symbols."""
    if not text:
        return ""
    cleaned = _THINK.sub(" ", text)
    cleaned = _FENCE.sub(" ", cleaned)
    cleaned = _INLINE.sub(r"\1", cleaned)
    cleaned = _LINK.sub(r"\1", cleaned)
    cleaned = _HEADING.sub("", cleaned)
    cleaned = _BULLET.sub("", cleaned)
    cleaned = cleaned.replace(">", " ")
    cleaned = _EMPHASIS.sub("", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip(" \t\r\n\"'")
    return cleaned
