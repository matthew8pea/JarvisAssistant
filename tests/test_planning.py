from core.memory import needs_plan
from skills.registry import SkillRegistry


def test_only_commands_are_planned():
    skills = SkillRegistry()
    for chat in ("are we on track to break that? its 61 right now its pretty close",
                 "the warmest christmas", "what game should i play", "how do i set up git"):
        assert not needs_plan(chat, skills), chat
    for command in ("close discord", "can you find my resume and open it", "hey jarvis please take a note"):
        assert needs_plan(command, skills), command
