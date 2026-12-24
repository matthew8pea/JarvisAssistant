"""Explicit commands for managing Jarvis's local long-term facts."""

import re

from skills.registry import Skill, SkillRegistry
from core.memory_store import MemoryStore


def register_memory_skills(registry: SkillRegistry, store: MemoryStore) -> None:
    def remember(text: str) -> str:
        fact = re.sub(
            r"^\s*(?:jarvis[, ]*)?remember(?: that)?\s*",
            "",
            text or "",
            flags=re.IGNORECASE,
        )
        return store.remember(fact)

    def review(_: str) -> str:
        return store.format_facts()

    def forget(text: str) -> str:
        target = re.sub(
            r"^\s*(?:jarvis[, ]*)?(?:forget|delete|remove)\s+"
            r"(?:saved\s+)?(?:memory|fact)(?:\s+item)?\s*",
            "",
            text or "",
            flags=re.IGNORECASE,
        )
        return store.forget(target)

    def search(text: str) -> str:
        query = re.sub(
            r"^\s*(?:search|find)\s+(?:my\s+)?memory\s+(?:for\s+)?",
            "",
            text or "",
            flags=re.IGNORECASE,
        )
        results = store.search(query, limit=8)
        if not results:
            return "I couldn't find a saved memory matching that."
        return "\n".join(
            f"Memory item {row['id']}: {row['fact']}" for row in results
        )

    registry.register(
        Skill(
            name="remember_fact",
            description="Save a user-provided fact to local long-term memory.",
            triggers=[r"remember (?:that )?.+"],
            handler=remember,
        )
    )
    registry.register(
        Skill(
            name="review_memory",
            description="Show saved long-term memory facts.",
            triggers=[
                "show memory",
                "review memory",
                "list saved memories",
                "what do you remember about me",
                "what have you remembered",
            ],
            handler=review,
        )
    )
    registry.register(
        Skill(
            name="search_memory",
            description="Search saved long-term memory facts.",
            triggers=[r"(?:search|find) (?:my )?memory (?:for )?.+"],
            handler=search,
        )
    )
    registry.register(
        Skill(
            name="forget_saved_memory",
            description="Forget one saved fact by its text or memory item ID.",
            triggers=[
                r"(?:forget|delete|remove) (?:saved )?(?:memory|fact)(?: item)? .+"
            ],
            handler=forget,
        )
    )
