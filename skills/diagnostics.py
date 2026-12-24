import platform

from skills.registry import Skill, SkillRegistry


def _ping_handler(_: str) -> str:
    return "Pong. Core systems are online."


def _system_status_handler(_: str) -> str:
    return f"Running on {platform.system()} {platform.release()}, {platform.machine()}."


def register_diagnostic_skills(registry: SkillRegistry) -> None:
    registry.register(
        Skill(
            name="ping",
            description="Check if Jarvis core systems are responsive.",
            triggers=["ping"],
            handler=_ping_handler,
        )
    )
    registry.register(
        Skill(
            name="base_status",
            description="Report basic operating system environment.",
            triggers=["base status", "system check"],
            handler=_system_status_handler,
        )
    )
