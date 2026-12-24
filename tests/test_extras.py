from datetime import datetime

from skills.extras import SavedTimers, parse_reminder
from skills.timers import TimerManager


def test_reminder_times():
    now = datetime(2026, 12, 23, 14, 0)
    assert parse_reminder("Remind me at 5pm to call", now) == (datetime(2026, 12, 23, 17, 0), "call")
    assert parse_reminder("remind me to stretch at 9:30", now)[0] == datetime(2026, 12, 23, 21, 30)
    assert parse_reminder("remind me at 1 pm to eat", now)[0] == datetime(2026, 12, 24, 13, 0)


def test_timers_survive_restart_and_cancel(tmp_path):
    first = TimerManager(print)
    SavedTimers(first, tmp_path / "t.json").start(600, "Reminder: x.")
    first.cancel_now = None
    second = TimerManager(print)
    saved = SavedTimers(second, tmp_path / "t.json")
    saved.restore()
    assert len(second._timers) == 1
    second.cancel()
    assert saved.load() == []
