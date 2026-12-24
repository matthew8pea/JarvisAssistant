"""Volume for one app, using the Windows mixer (pycaw)."""
import re

from audio.phrases import normalize_text
from skills.registry import Skill
from skills.tools import Tool

_APP = r"(?:the )?(?P<app>[a-z0-9 ]+?)"
_SET = rf"(?:set|turn) {_APP}(?: volume)? to (?P<level>\d{{1,3}})(?: percent)?"
# The app name runs to the end, not counting polite words.
_MUTE = rf"(?P<mute>mute|unmute) {_APP}(?=(?: (?:please|for me|now|jarvis|thanks|thank you))*$)"


def set_app_volume(app: str, level=None, mute=None) -> str:
    wanted = normalize_text(app).replace(" ", "")
    if len(wanted) < 3:
        return "Which app?"
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()  # needed on whichever thread calls this
        sessions = AudioUtilities.GetAllSessions()
    except (ImportError, OSError) as exc:
        return f"App volume isn't available: {exc}"
    found = [s for s in sessions if s.Process and wanted in s.Process.name().lower().removesuffix(".exe").replace(" ", "")]
    if not found:
        return f"{app} isn't playing audio right now, so it isn't in the mixer."
    for session in found:
        if level is not None:
            session.SimpleAudioVolume.SetMasterVolume(max(0, min(100, int(level))) / 100, None)
        if mute is not None:
            session.SimpleAudioVolume.SetMute(int(mute), None)
    if level is not None:
        return f"Set {app} to {max(0, min(100, int(level)))} percent."
    return f"{'Muted' if mute else 'Unmuted'} {app}."


def register_app_volume(skills, toolbox, dry_run: bool = False) -> None:
    def change(app, level=None, mute=None):
        return f"Dry run. I would change {app}." if dry_run else set_app_volume(app, level, mute)

    def command(text):
        normal = normalize_text(text)
        match = re.search(_SET, normal)
        if match:
            return change(match["app"], level=match["level"])
        match = re.search(_MUTE, normal)
        return change(match["app"], mute=match["mute"] == "mute")

    triggers = [_SET.replace("?P<app>", "?:").replace("?P<level>", "?:"),
                _MUTE.replace("?P<app>", "?:").replace("?P<mute>", "?:")]
    skills.register(Skill("app_volume", "Set or mute one app's volume.", triggers, command))
    toolbox._tools["app_volume"] = Tool(
        "app_volume", "Set the volume of one app, from 0 to 100.",
        {"app": ("string", "app name", True), "level": ("number", "percent", True)},
        lambda a: set_app_volume(str(a["app"]), level=float(a["level"])),
    )
