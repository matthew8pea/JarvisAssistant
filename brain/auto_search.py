"""Decide when a question needs a web search, without waiting to be asked."""
import re

_LOOK = re.compile(r"\b(?:look\w? (?:it|that|this) up|google (?:it|that)|check (?:online|the web)|are you sure|that(?:'s| is) (?:wrong|not right|incorrect))\b", re.I)
_FRESH = re.compile(
    r"\b(?:latest|newest|recent|recently|currently|right now|this (?:year|week|month|season)|today|tonight|"
    r"yesterday|last (?:time|year|white|one)|in how long|how long (?:has it been|since)|since when|on record|"
    r"record|warmest|coldest|snowiest|who won|score|price of|news|release date|come out|who is the|"
    r"when (?:was|is|did|does)|first .+ (?:in|since)|white c\w+mas)\b", re.I)
_PERSONAL = re.compile(r"\b(?:my|code|script|function|timer|reminder|note)\b", re.I)
_FOLLOW_UP = re.compile(r"^(?:and|what about|how about|during|in|on|for|since|but)\b", re.I)
# Factual questions. A model can't tell when its memory is wrong, so these get checked.
_FACT = re.compile(
    r"^(?:(?:hey|ok|okay|so|and|jarvis|please)[,\s]+)*"
    r"(?:who|whose|what|which|when|where|how (?:many|much|old)|is|are|was|were|did|does|has|have)\b", re.I)
_NOT_FACT = re.compile(r"\b(?:i|me|my|we|our|you|your|code|script|function|timer|reminder|note|time is it)\b|\d\s*[-+*/x]\s*\d", re.I)
_PRONOUN = re.compile(r"\b(?:he|she|they|it|that|this|those|him|her|them)\b", re.I)


def auto_query(text: str, previous: str, searched_last: str) -> str:
    """The search to run for this message, or an empty string for none."""
    topic = searched_last or previous
    if _LOOK.search(text):
        rest = _LOOK.sub("", text).strip(" ,.?!")
        return f"{topic} {rest}".strip()
    if searched_last and len(text.split()) <= 7 and _FOLLOW_UP.search(text):
        return f"{searched_last} {text}"
    if _FRESH.search(text) and not _PERSONAL.search(text):
        return f"{previous} {text}" if previous and _FOLLOW_UP.search(text) else text
    if _FACT.search(text) and not _NOT_FACT.search(text):
        return f"{topic} {text}" if topic and _PRONOUN.search(text) else text
    return ""
