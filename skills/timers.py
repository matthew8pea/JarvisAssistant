"""Spoken timers and reminders. They last only while Jarvis is running."""

import re
import threading
from typing import Callable

from audio.phrases import normalize_text
from skills.registry import Skill, SkillRegistry

_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty five": 45, "sixty": 60,
}
_SECONDS = {"second": 1, "minute": 60, "hour": 3600}
_AMOUNT = r"(?:\d{1,4}|" + "|".join(_WORDS) + r")"
_UNIT = r"(?:second|minute|hour)s?"
_DURATION = rf"(?P<amount>{_AMOUNT}) (?P<unit>{_UNIT})"
_PLAIN = rf"{_AMOUNT} {_UNIT}"

_TIMER = [
    rf"(?:(?:set|start) )?(?:a |an )?timer for {_PLAIN}",
    rf"(?:(?:set|start) )?(?:a |an )?{_AMOUNT} (?:second|minute|hour) timer",
]
_REMINDER = [rf"remind me in {_PLAIN} to .+", rf"remind me to .+ in {_PLAIN}"]
_CANCEL = [r"(?:cancel|stop|clear) (?:the |my |all )?(?:timers?|reminders?)"]


class TimerManager:
    def __init__(self, announce: Callable[[str], None]) -> None:
        self._announce = announce
        self._timers: list[threading.Timer] = []

    def start(self, seconds: int, message: str) -> None:
        timer = threading.Timer(seconds, self._announce, args=(message,))
        timer.daemon = True
        self._timers = [t for t in self._timers if t.is_alive()]
        self._timers.append(timer)
        timer.start()

    def set(self, text: str) -> str:
        normalized = normalize_text(text)
        match = re.search(_DURATION, normalized) or re.search(
            rf"(?P<amount>{_AMOUNT}) (?P<unit>second|minute|hour) timer", normalized
        )
        # For reminders the time is the "in ..." part, not any number inside the task.
        polite = r"(?: (?:please|thanks|thank you|jarvis))*"
        before = re.search(rf"remind me in {_DURATION} to (?P<task>.+?){polite}$", normalized)
        after = re.search(rf"remind me to (?P<task>.+) in {_DURATION}{polite}$", normalized)
        task = before or after
        match = task or match
        raw = match["amount"]
        amount = int(raw) if raw.isdigit() else _WORDS[raw]
        unit = match["unit"].rstrip("s")
        length = f"{amount} {unit}{'' if amount == 1 else 's'}"
        if task:
            what = task["task"]
            self.start(amount * _SECONDS[unit], f"Reminder: {what}.")
            return f"Okay, I'll remind you in {length}."
        self.start(amount * _SECONDS[unit], f"Your {length} timer is done.")
        return f"Timer set for {length}."

    def cancel(self, _: str = "") -> str:
        active = [t for t in self._timers if t.is_alive()]
        for timer in active:
            timer.cancel()
        self._timers.clear()
        return "Timers and reminders cancelled." if active else "Nothing is running."


def register_timer_skills(registry: SkillRegistry, timers: TimerManager) -> None:
    registry.register(Skill("timer", "Set a timer or reminder.", _TIMER + _REMINDER, timers.set))
    registry.register(Skill("cancel_timers", "Cancel timers and reminders.", _CANCEL, timers.cancel))
