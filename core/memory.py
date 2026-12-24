"""Saved conversations and facts, plus planning before actions."""
import json
import re
from datetime import datetime
from pathlib import Path

import requests

from audio.phrases import normalize_text
from core.memory_store import MemoryStore
from skills.registry import _LEAD, _TAIL

DATA = Path(__file__).resolve().parent.parent / "data"
# The verb has to open the request (or follow "and"/"then"), so "that's pretty close" isn't a command.
_ACTION = re.compile(
    r"(?:^|\b(?:and|then) )(?:(?:hey|ok|okay|jarvis|please|now|can you|could you|would you|will you|"
    r"i need you to|i want you to) )*"
    r"(?:open|launch|start|close|find|take|shut down|restart|lock|play|pause|skip|note|make a note|"
    r"set|turn|mute|unmute|volume|remind)\b")


class _FactsEditor:
    """Lets the Memory window edit the database like a text file."""

    def __init__(self, memory) -> None:
        self.memory = memory

    def is_file(self) -> bool:
        return True

    def read_text(self, **_) -> str:
        return "\n".join(self.memory.facts())

    def write_text(self, text: str, **_) -> None:
        self.memory.store.replace_all(text.splitlines())


class Memory:
    def __init__(self, folder: Path = DATA) -> None:
        folder.mkdir(exist_ok=True)
        self.log = folder / "chat.jsonl"
        self.store = MemoryStore(data_dir=folder)
        old = folder / "facts.txt"
        if old.is_file():  # move facts from the earlier text file, once
            for line in old.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.store.remember(line)
            old.replace(folder / "facts.txt.imported")
        self.facts_file = _FactsEditor(self)
        self.routines_file = folder / "routines.txt"

    def add(self, who: str, text: str) -> None:
        with self.log.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"when": f"{datetime.now():%Y-%m-%d %H:%M}", "who": who, "text": text}) + "\n")

    def entries(self) -> list:
        if not self.log.is_file():
            return []
        found = []
        for line in self.log.read_text(encoding="utf-8").splitlines():
            try:
                found.append(json.loads(line))
            except ValueError:
                pass  # a half-written line from a crash
        return found

    def facts(self) -> list:
        return [row["fact"] for row in reversed(self.store.list_facts(limit=500))]

    def remember(self, fact: str) -> None:
        self.store.remember(fact)

    def routines(self) -> dict:
        """One routine per line:  name: step; step; step"""
        found = {}
        if self.routines_file.is_file():
            for line in self.routines_file.read_text(encoding="utf-8").splitlines():
                name, _, steps = line.partition(":")
                steps = [s.strip() for s in steps.split(";") if s.strip()]
                if normalize_text(name) and steps:
                    found[normalize_text(name)] = steps
        return found

    def context(self, question: str) -> str:
        """Saved facts, plus older lines that share words with the question."""
        words = {w for w in normalize_text(question).split() if len(w) > 3}
        older = self.entries()[:-12]
        scored = [(len(words & set(normalize_text(e["text"]).split())), i) for i, e in enumerate(older)]
        best = sorted(i for score, i in sorted(scored, reverse=True)[:4] if score)
        text = ""
        # Facts that share words with the question come first, then the newest.
        facts = sorted(reversed(self.facts()), key=lambda f: -len(words & set(normalize_text(f).split())))[:30]
        if facts:
            text += "\nKnown facts about the user: " + "; ".join(facts)
        if best:
            text += "\nFrom earlier conversations:\n" + "\n".join(
                f"{older[i]['when']} {older[i]['who']}: {older[i]['text'][:200]}" for i in best)
        return text


def needs_plan(text: str, skills) -> bool:
    """Plan for actions the model handles, not instant built-in commands."""
    normal = normalize_text(text)
    built_in = any(re.fullmatch(f"{_LEAD}(?:{t}){_TAIL}", normal) for s in skills.list_skills() for t in s.triggers)
    return not built_in and bool(_ACTION.search(normal))


def make_plan(brain, text: str) -> str:
    """A short numbered plan, or an empty string if none is needed or possible."""
    tools = "; ".join(f"{t['function']['name']}: {t['function']['description']}" for t in brain.toolbox.schemas())
    prompt = (f"Tools: {tools}\nWrite a plan of at most 4 short numbered steps for this request, "
              f"using only those tools. Do not carry it out. If it is a question or chat, "
              f"or no tool is needed, reply NONE.\nRequest: {text}")
    try:
        reply = requests.post(f"{brain.base_url}/api/chat", timeout=brain.timeout_seconds, json={
            "model": brain.model, "stream": False, "think": False,
            "messages": [{"role": "user", "content": prompt}], "options": {"temperature": 0.1, "num_ctx": brain.num_ctx},
        })
        reply.raise_for_status()
        plan = reply.json()["message"]["content"].strip()
    except (requests.RequestException, ValueError, KeyError):
        return ""
    return "" if plan.upper().startswith("NONE") else plan


_PRIVATE = re.compile(r"password|passcode|\bpin\b|card number|social security|\bssn\b|\d{6,}", re.I)


def learn(brain, memory: Memory, text: str) -> str:
    """Pick out one lasting fact from what the user said. Empty string if none."""
    if re.match(r"\W*(?:jarvis\W+)?(?:remember|forget|delete|remove|show|search)\b", text, re.I):
        return ""  # memory commands are already handled
    if _PRIVATE.search(text) or not re.search(r"\b(i|i'm|im|my)\b", text, re.I):
        return ""
    prompt = ("If this message states a lasting fact about the user (name, preference, project, "
              "person, habit), write it as one short sentence. Questions, commands and passing "
              f"moods are not facts. Otherwise reply NONE.\nMessage: {text}")
    try:
        reply = requests.post(f"{brain.base_url}/api/chat", timeout=brain.timeout_seconds, json={
            "model": brain.model, "stream": False, "think": False,
            "messages": [{"role": "user", "content": prompt}], "options": {"temperature": 0, "num_ctx": brain.num_ctx},
        })
        reply.raise_for_status()
        fact = " ".join(reply.json()["message"]["content"].split())
    except (requests.RequestException, ValueError, KeyError):
        return ""
    known = {normalize_text(f) for f in memory.facts()}
    if fact.upper().startswith("NONE") or len(fact) > 160 or _PRIVATE.search(fact) or normalize_text(fact) in known:
        return ""
    memory.remember(fact)
    return fact
