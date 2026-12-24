"""Small SQLite store for facts the user explicitly asks Jarvis to remember.

The database stays under the project data directory. No network service or
additional third-party package is required.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
_WORDS = re.compile(r"[\w'-]+", re.UNICODE)


class MemoryStore:
    def __init__(self, base_dir: Path | str | None = None, data_dir: Path | None = None) -> None:
        self.base_dir = Path(base_dir) if base_dir is not None else BASE_DIR
        self.data_dir = Path(data_dir) if data_dir else self.base_dir / "data"
        self.database = self.data_dir / "jarvis_memory.sqlite3"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact TEXT NOT NULL,
                    fact_key TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    @staticmethod
    def _clean(value: Any) -> str:
        return " ".join(str(value or "").split()).strip()

    def remember(self, fact: str) -> str:
        cleaned = self._clean(fact)
        if not cleaned:
            return "Tell me the fact you want me to remember."
        if len(cleaned) > 1200:
            return "That fact is too long. Keep saved facts under 1,200 characters."
        key = cleaned.casefold()
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id FROM facts WHERE fact_key = ?", (key,)
            ).fetchone()
            if row:
                return f"I already have that saved as memory item {row['id']}."
            cursor = connection.execute(
                "INSERT INTO facts (fact, fact_key) VALUES (?, ?)",
                (cleaned, key),
            )
            return f"Saved as memory item {cursor.lastrowid}."

    def list_facts(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, fact, created_at FROM facts ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 500)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        cleaned = self._clean(query)
        if not cleaned:
            return []
        tokens = {token.casefold() for token in _WORDS.findall(cleaned) if len(token) > 1}
        rows = self.list_facts(limit=500)
        ranked: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            fact = row["fact"].casefold()
            fact_tokens = {token.casefold() for token in _WORDS.findall(fact)}
            overlap = len(tokens & fact_tokens)
            if cleaned.casefold() in fact:
                overlap += 4
            if overlap:
                ranked.append((overlap, row))
        ranked.sort(key=lambda item: (item[0], item[1]["id"]), reverse=True)
        return [row for _, row in ranked[:max(1, min(int(limit), 20))]]

    def context_for(self, query: str, max_chars: int = 1600) -> str:
        matches = self.search(query, limit=5)
        if not matches:
            return ""
        lines = []
        used = 0
        for row in matches:
            line = f"[Memory {row['id']}] {row['fact']}"
            if used + len(line) > max_chars:
                remaining = max_chars - used
                if remaining > 40:
                    lines.append(line[:remaining])
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines)

    def forget(self, query: str) -> str:
        cleaned = self._clean(query)
        if not cleaned:
            return "Tell me which saved memory item to forget."
        with self._connection() as connection:
            if cleaned.isdigit():
                row = connection.execute(
                    "SELECT id, fact FROM facts WHERE id = ?", (int(cleaned),)
                ).fetchone()
                matches = [dict(row)] if row else []
            else:
                exact = connection.execute(
                    "SELECT id, fact FROM facts WHERE fact_key = ?",
                    (cleaned.casefold(),),
                ).fetchone()
                if exact:
                    matches = [dict(exact)]
                else:
                    rows = connection.execute(
                        "SELECT id, fact FROM facts ORDER BY id DESC"
                    ).fetchall()
                    needle = cleaned.casefold()
                    matches = [
                        dict(row) for row in rows
                        if needle in str(row["fact"]).casefold()
                    ]
            if not matches:
                return "I couldn't find a saved memory matching that."
            if len(matches) > 1:
                choices = "; ".join(
                    f"{row['id']}: {row['fact'][:90]}" for row in matches[:5]
                )
                return (
                    "Several saved memories match. Say 'forget memory item' followed "
                    f"by one ID: {choices}"
                )
            memory_id = int(matches[0]["id"])
            connection.execute("DELETE FROM facts WHERE id = ?", (memory_id,))
            return f"Forgot memory item {memory_id}."

    def replace_all(self, facts: list) -> None:
        """Save what the user left in the Memory editor."""
        cleaned = {self._clean(f).casefold(): self._clean(f) for f in facts if self._clean(f)}
        with self._connection() as connection:
            old = {row["fact_key"] for row in connection.execute("SELECT fact_key FROM facts")}
            connection.executemany("DELETE FROM facts WHERE fact_key = ?", [(k,) for k in old - cleaned.keys()])
            connection.executemany("INSERT INTO facts (fact, fact_key) VALUES (?, ?)",
                                   [(f, k) for k, f in cleaned.items() if k not in old])

    def format_facts(self, limit: int = 50) -> str:
        facts = self.list_facts(limit=limit)
        if not facts:
            return "There are no saved facts yet. Say 'remember' followed by a fact to add one."
        return "\n".join(
            f"Memory item {row['id']}: {row['fact']}" for row in facts
        )
