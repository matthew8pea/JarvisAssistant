from dataclasses import dataclass, field
import re
from typing import Callable, Dict, List, Optional

from audio.phrases import normalize_text

# Polite words allowed around a command. Anything else means it isn't a command.
_LEAD = r"(?:(?:hey|ok|okay|jarvis|please|can you|could you|would you|will you|tell me|show me|show|check|run a|run) )*"
_TAIL = r"(?: (?:please|for me|now|jarvis|thanks|thank you))*"


@dataclass
class Skill:
    name: str
    description: str
    triggers: List[str]
    handler: Callable[..., str]
    parameters: Dict[str, str] = field(default_factory=dict)


class SkillRegistry:
    def __init__(self) -> None:
        self._skills: Dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        self._skills[skill.name] = skill

    def list_skills(self) -> List[Skill]:
        return list(self._skills.values())

    def match_and_run(self, user_input: str) -> Optional[str]:
        """Run a skill only when the whole input is one of its commands.

        Each trigger is a regular expression matched against normalized text.
        """
        normalized = normalize_text(user_input)
        if not normalized:
            return None
        for skill in self._skills.values():
            for trigger in skill.triggers:
                if re.fullmatch(f"{_LEAD}(?:{trigger}){_TAIL}", normalized):
                    return skill.handler(user_input)
        return None
