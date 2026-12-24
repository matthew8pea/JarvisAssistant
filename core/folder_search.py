"""Keyword search over folders the user picks. Nothing leaves the PC."""
import math
import os
import re
import zipfile
from pathlib import Path

ASKS = re.compile(r"\b(?:my|the) (?:[\w.-]+ )?(?:files?|folders?|project|code|scripts?|book|drafts?|notes file)\b", re.I)
TYPES = {".py", ".lua", ".luau", ".js", ".ts", ".cs", ".html", ".css", ".txt", ".md", ".json", ".docx"}
SKIP = {"venv", "node_modules", "__pycache__", "models", "logs"}
_SECRET = re.compile(r"secret|password|token|credential|api[_-]?key", re.I)
_STOP = set("a an and are do does file files folder how in is it my of on project script search the to what where which".split())
_cache: dict = {}


def _words(text: str) -> list:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)  # GameManager -> Game Manager
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


def _read(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as doc:
            xml = doc.read("word/document.xml").decode("utf-8", "ignore")
        return re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n"))
    return path.read_text(encoding="utf-8", errors="ignore")


def _chunks(path: Path) -> list:
    stamp = path.stat().st_mtime
    if _cache.get(path, (None,))[0] != stamp:
        text = _read(path)
        parts = [text[i:i + 1500] for i in range(0, len(text), 1300)]
        _cache[path] = (stamp, [(part, set(_words(part))) for part in parts])
    return _cache[path][1]


def _files(folders: list):
    for folder in folders:
        for root, dirs, names in os.walk(os.path.expandvars(folder.strip().strip('"'))):
            dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
            for name in names:
                path = Path(root, name)
                if path.suffix.lower() in TYPES and not name.startswith(".") and not _SECRET.search(name):
                    try:
                        if path.stat().st_size <= 1_000_000:
                            yield path
                    except OSError:
                        pass


def search(folders: list, question: str, limit: int = 5) -> list:
    """The best matching (path, text) pieces. File name matches count extra."""
    wanted = set(_words(question))
    pieces = []
    for number, path in enumerate(_files(folders)):
        if number >= 3000:
            break
        try:
            pieces += [(path, text, words) for text, words in _chunks(path)]
        except (OSError, zipfile.BadZipFile, KeyError):
            pass
    # Rare words are worth more than ones found everywhere.
    weight = {w: math.log(1 + len(pieces) / (1 + sum(w in p[2] for p in pieces))) for w in wanted}
    scored = []
    for order, (path, text, words) in enumerate(pieces):
        score = sum(weight[w] for w in wanted & words) + 3 * sum(weight[w] for w in wanted & set(_words(path.stem)))
        if score:
            scored.append((-score, order, path, text))
    return [(path, text) for _, _, path, text in sorted(scored)[:limit]]
