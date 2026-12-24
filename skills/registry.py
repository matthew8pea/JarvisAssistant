from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from audio.phrases import contains_phrase, normalize_text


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
        """Run the skill with the longest matching trigger, if any."""
        normalized = normalize_text(user_input)
        if not normalized:
            return None
        best: Optional[Skill] = None
        best_len = -1
        for skill in self._skills.values():
            for trigger in skill.triggers:
                if contains_phrase(normalized, trigger) and len(normalize_text(trigger)) > best_len:
                    best = skill
                    best_len = len(normalize_text(trigger))
        if best is None:
            return None
        return best.handler(user_input)
