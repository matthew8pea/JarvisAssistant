from audio.vad import CommandCapture, VadConfig
from brain.ollama_brain import OllamaBrain
from skills.timers import TimerManager
from skills.tools import ToolBox


def test_waiting_does_not_use_up_the_recording_limit():
    capture = CommandCapture(VadConfig(speech_start_timeout=3600, max_command_seconds=18))
    for _ in range(250):
        capture.feed(0.0, False)
    decisions = [capture.feed(0.2, True) for _ in range(100)]
    assert "endpoint" not in decisions


def test_reminder_uses_the_in_time():
    timers = TimerManager(print)
    started = []
    timers.start = lambda seconds, message: started.append((seconds, message))
    timers.set("remind me to take a second pill in 10 minutes please")
    assert started == [(600, "Reminder: take a second pill.")]


def test_set_volume_cannot_lock():
    toolbox = ToolBox(TimerManager(print), ask=lambda _: False)
    assert "Volume can go" in toolbox.run("set_volume", {"action": "lock the pc"})


def test_history_starts_with_a_question():
    brain = OllamaBrain("http://x", "m", history_messages=4)
    for role in ["user", "assistant", "user", "assistant", "user"]:
        brain._remember(role, "x")
    assert brain._history[0]["role"] == "user"
