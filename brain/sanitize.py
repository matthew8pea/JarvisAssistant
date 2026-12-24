import re

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE = re.compile(r"```.*?```", re.DOTALL)
_INLINE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_BULLET = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
_QUOTE = re.compile(r"^\s{0,3}>\s?", re.MULTILINE)
# Paired markers only, so my_var, 2 * 3 and a > b are left alone.
_EMPHASIS = re.compile(r"(?<!\w)(\*{1,3}|_{1,3}|~~)(?=\S)(.+?)(?<=\S)\1(?!\w)")
_WHITESPACE = re.compile(r"\s+")


def strip_thinking(text: str) -> str:
    """Remove hidden reasoning but keep code and formatting for the screen."""
    return _THINK.sub("", text or "").strip()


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
    cleaned = _QUOTE.sub("", cleaned)
    cleaned = _EMPHASIS.sub(r"\2", cleaned)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip(" \t\r\n\"'")
    return cleaned
