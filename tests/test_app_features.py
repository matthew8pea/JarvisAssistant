import sys
import types

from core.memory import Memory, learn
from skills.app_volume import register_app_volume
from skills.registry import SkillRegistry


def test_app_volume_commands(monkeypatch):
    calls = []
    mixer = types.SimpleNamespace(SetMasterVolume=lambda v, _: calls.append(v), SetMute=lambda m, _: calls.append(m))
    session = types.SimpleNamespace(Process=types.SimpleNamespace(name=lambda: "Spotify.exe"), SimpleAudioVolume=mixer)
    pycaw = types.SimpleNamespace(AudioUtilities=types.SimpleNamespace(GetAllSessions=lambda: [session]))
    monkeypatch.setitem(sys.modules, "comtypes", types.SimpleNamespace(CoInitialize=lambda: None))
    monkeypatch.setitem(sys.modules, "pycaw", types.SimpleNamespace(pycaw=pycaw))
    monkeypatch.setitem(sys.modules, "pycaw.pycaw", pycaw)
    skills, toolbox = SkillRegistry(), types.SimpleNamespace(_tools={})
    register_app_volume(skills, toolbox)
    skills.match_and_run("set Spotify to 30%")
    skills.match_and_run("mute spotify")
    assert calls == [0.3, 1]
    assert skills.match_and_run("what should I set my goals to") is None


def test_routines_and_private_text(tmp_path):
    memory = Memory(tmp_path)
    memory.routines_file.write_text("Game Mode: open steam; set spotify to 30\n", encoding="utf-8")
    assert memory.routines() == {"game mode": ["open steam", "set spotify to 30"]}
    assert learn(None, memory, "my password is hunter2") == ""
