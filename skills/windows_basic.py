"""Offline Windows skills: clock, stats, allowlisted apps, volume and lock."""

import os
import platform
import re
import subprocess
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus
from typing import Optional

from audio.phrases import contains_phrase, normalize_text
from skills.registry import Skill, SkillRegistry

_OPEN_TARGETS = (
    "google chrome",
    "notepad",
    "calculator",
    "calc",
    "chrome",
    "default browser",
    "browser",
    "file explorer",
    "explorer",
    "task manager",
    "control panel",
    "windows settings",
    "settings",
    "downloads",
    "youtube",
    "google",
)

_MEDIA_PHRASES = (
    ("lock the computer", "lock"),
    ("lock my computer", "lock"),
    ("lock the pc", "lock"),
    ("lock my pc", "lock"),
    ("lock the screen", "lock"),
    ("lock my screen", "lock"),
    ("lock workstation", "lock"),
    ("lock the workstation", "lock"),
    ("turn up the volume", "up"),
    ("turn the volume up", "up"),
    ("volume up", "up"),
    ("turn down the volume", "down"),
    ("turn the volume down", "down"),
    ("volume down", "down"),
    ("unmute", "unmute"),
    ("unmute the volume", "unmute"),
    ("unmute the sound", "unmute"),
    ("unmute the computer", "unmute"),
    ("mute", "mute"),
    ("mute the volume", "mute"),
    ("mute the sound", "mute"),
    ("mute the computer", "mute"),
)

_VK = {
    "mute": 0xAD,
    "up": 0xAF,
    "down": 0xAE,
}
_KEYUP = 0x0002


def _is_windows() -> bool:
    return platform.system().lower() == "windows"


_SHELL_FOLDERS = {
    "Desktop": "Desktop",
    "Documents": "Personal",
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Pictures": "My Pictures",
}


def user_folder(name: str) -> Path:
    """Where Windows really keeps a user folder, which may be inside OneDrive."""
    if _is_windows():
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                value, _ = winreg.QueryValueEx(key, _SHELL_FOLDERS[name])
            return Path(os.path.expandvars(value))
        except (ImportError, OSError, KeyError):
            pass
    return Path.home() / name


def speak_clock(text: str, now: Optional[datetime] = None) -> str:
    moment = now or datetime.now()
    hour = str(int(moment.strftime("%I")))
    minute = moment.strftime("%M")
    ampm = moment.strftime("%p")
    spoken_time = f"{hour}:{minute} {ampm}"
    spoken_date = f"{moment.strftime('%A, %B')} {moment.day}"
    normalized = normalize_text(text)
    wants_time = "time" in normalized.split()
    wants_date = "date" in normalized.split() or "day" in normalized.split()
    if wants_time and wants_date:
        return f"It's {spoken_time} on {spoken_date}."
    if wants_date and not wants_time:
        return f"Today is {spoken_date}."
    return f"It's {spoken_time}."


def speak_system_stats() -> str:
    try:
        import psutil
    except ImportError:
        return "System stats need the psutil package. Install requirements and try again."

    cpu = psutil.cpu_percent(interval=0.3)
    ram = psutil.virtual_memory().percent
    parts = [
        f"CPU is at {round(cpu)} percent.",
        f"Memory is at {round(ram)} percent.",
    ]
    try:
        system_drive = os.environ.get("SystemDrive", "C:") + os.sep
        disk = psutil.disk_usage(system_drive)
        free_gb = disk.free / (1024 ** 3)
        total_gb = disk.total / (1024 ** 3)
        parts.append(f"System drive has {free_gb:.1f} gigabytes free of {total_gb:.1f}.")
    except (OSError, AttributeError, PermissionError):
        pass
    try:
        uptime_seconds = max(0, int(datetime.now().timestamp() - psutil.boot_time()))
        uptime = timedelta(seconds=uptime_seconds)
        days = uptime.days
        hours, remainder = divmod(uptime.seconds, 3600)
        minutes = remainder // 60
        parts.append(f"System uptime is {days} days, {hours} hours, and {minutes} minutes.")
    except (OSError, AttributeError, ValueError):
        pass
    try:
        battery = psutil.sensors_battery()
    except (OSError, AttributeError):
        battery = None
    if battery is None:
        parts.append("No battery is detected.")
    else:
        state = "charging" if battery.power_plugged else "on battery"
        parts.append(f"Battery is at {round(battery.percent)} percent, {state}.")
    return " ".join(parts)


def extract_open_target(text: str) -> Optional[str]:
    """Return an allowlisted target, empty string if unknown, or None if not an open command."""
    normalized = normalize_text(text)
    if not contains_phrase(normalized, "open"):
        return None
    after = normalized.split("open", 1)[1]
    after = " ".join(
        word
        for word in after.split()
        if word not in {"up", "the", "my", "a", "an", "app", "application", "please"}
    )
    for key in _OPEN_TARGETS:
        if contains_phrase(after, key):
            return key
    return ""


def open_target(text: str, dry_run: bool = False) -> str:
    target = extract_open_target(text)
    if target is None or target == "":
        return "I can open Notepad, Calculator, Chrome, YouTube, or Google."
    labels = {
        "calc": "Calculator",
        "calculator": "Calculator",
        "notepad": "Notepad",
        "chrome": "Chrome",
        "google chrome": "Chrome",
        "default browser": "Default browser",
        "browser": "Default browser",
        "file explorer": "File Explorer",
        "explorer": "File Explorer",
        "task manager": "Task Manager",
        "control panel": "Control Panel",
        "settings": "Windows Settings",
        "windows settings": "Windows Settings",
        "downloads": "Downloads folder",
        "youtube": "YouTube",
        "google": "Google",
    }
    label = labels.get(target, "that application")
    if dry_run:
        return f"Dry run. I would open {label}."
    windows_only = {
        "notepad", "calculator", "calc", "chrome", "google chrome",
        "file explorer", "explorer", "task manager", "control panel",
        "settings", "windows settings", "downloads",
    }
    if not _is_windows() and target in windows_only:
        return f"{label} launches on Windows. This machine is {platform.system()}."
    try:
        if target == "youtube":
            webbrowser.open("https://www.youtube.com")
        elif target == "google":
            webbrowser.open("https://www.google.com")
        elif target in {"browser", "default browser"}:
            webbrowser.open("https://www.google.com")
        elif target in {"chrome", "google chrome"}:
            if not _launch_chrome():
                webbrowser.open("https://www.google.com")
                return "I couldn't find Chrome, so I opened your default browser."
        elif target in {"file explorer", "explorer"}:
            _spawn(["explorer.exe"])
        elif target == "task manager":
            _spawn(["taskmgr.exe"])
        elif target == "control panel":
            _spawn(["control.exe"])
        elif target in {"settings", "windows settings"}:
            os.startfile("ms-settings:")
        elif target == "downloads":
            downloads = str(user_folder("Downloads"))
            if not os.path.isdir(downloads):
                return "I couldn't find your Downloads folder."
            os.startfile(downloads)
        else:
            exe = "calc.exe" if target in {"calc", "calculator"} else "notepad.exe"
            _spawn([exe])
    except (OSError, AttributeError):
        return f"I couldn't launch {label}."
    return f"Opening {label}."


def _chrome_candidates() -> list[str]:
    roots = [
        os.environ.get("PROGRAMFILES", r"C:\Program Files"),
        os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
    ]
    local = os.environ.get("LOCALAPPDATA", "")
    paths = [
        os.path.join(root, "Google", "Chrome", "Application", "chrome.exe")
        for root in roots
        if root
    ]
    if local:
        paths.append(os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"))
    return paths


def _launch_chrome() -> bool:
    for path in _chrome_candidates():
        if path and os.path.isfile(path):
            _spawn([path])
            return True
    return False


def _spawn(args: list[str]) -> None:
    kwargs: dict = {}
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if creationflags:
        kwargs["creationflags"] = creationflags
    subprocess.Popen(args, shell=False, **kwargs)


def media_kind(text: str) -> Optional[str]:
    normalized = normalize_text(text)
    best = None
    best_len = -1
    for phrase, kind in _MEDIA_PHRASES:
        if contains_phrase(normalized, phrase) and len(phrase) > best_len:
            best = kind
            best_len = len(phrase)
    return best


def media_action(text: str, dry_run: bool = False) -> str:
    kind = media_kind(text)
    if kind is None:
        return "I can raise the volume, lower it, mute, or lock the screen."
    acted = _is_windows() and not dry_run
    if acted:
        _perform_media(kind)
    return _media_line(kind, acted=acted, dry_run=dry_run)


def _media_line(kind: str, acted: bool, dry_run: bool) -> str:
    if dry_run:
        names = {
            "up": "raise the volume",
            "down": "lower the volume",
            "mute": "mute the volume",
            "unmute": "unmute the volume",
            "lock": "lock the workstation",
        }
        return f"Dry run. I would {names[kind]}."
    if not acted:
        names = {
            "up": "Volume up",
            "down": "Volume down",
            "mute": "Mute",
            "unmute": "Unmute",
            "lock": "Lock",
        }
        return f"{names[kind]} only runs on Windows, so nothing was changed."
    done = {
        "up": "Volume up.",
        "down": "Volume down.",
        "mute": "Muted.",
        "unmute": "Unmuted.",
        "lock": "Locking the workstation.",
    }
    return done[kind]


def _perform_media(kind: str) -> None:
    if kind == "lock":
        ctypes = __import__("ctypes")
        ctypes.windll.user32.LockWorkStation()
        return
    if kind in {"up", "down"}:
        keys = [_VK[kind]] * 4
    else:
        # The mute key is a toggle. Volume up always unmutes, so start from there.
        keys = [_VK["up"], _VK["down"]]
        if kind == "mute":
            keys.append(_VK["mute"])
    ctypes = __import__("ctypes")
    user32 = ctypes.windll.user32
    for vk in keys:
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, _KEYUP, 0)


def extract_search_query(text: str) -> str:
    """Extract a query only from explicit search-style commands."""
    original = (text or "").strip()
    match = re.match(
        r"(?:(?:hey|ok|okay|jarvis|please|can you|could you|would you|will you)[,\s]+)*"
        r"(?:search(?: the web| the internet| online| google)? for|google search for|open a search for|look up|find online) +(.+)",
        original,
        re.IGNORECASE,
    )
    return match.group(1).strip(" .?!") if match else ""


def search_web(text: str, dry_run: bool = False) -> str:
    """Open a Google results page for a user-provided query."""
    query = extract_search_query(text)
    if not query:
        return "Tell me what you want me to search for, such as 'search for weather in Pittsburgh'."
    if dry_run:
        return f"Dry run. I would search the web for {query}."
    try:
        webbrowser.open(f"https://www.google.com/search?q={quote_plus(query)}")
    except Exception:
        return "I couldn't open the web browser."
    return f"Searching the web for {query}."


def _help_response(_: str) -> str:
    return (
        "I can answer general questions with the local Ollama model, tell the time and date, "
        "report CPU, memory, disk space, battery, and uptime, open Notepad, Calculator, Chrome, "
        "your default browser, File Explorer, Task Manager, Settings, Control Panel, Downloads, "
        "Google, or YouTube, "
        "search the web and read you the answer, control volume, lock the workstation, "
        "set timers and reminders, and forget our recent conversation. "
        "Ask in your own words and I can also open websites, control playback, take screenshots, "
        "keep notes and find files. I ask before locking, closing apps, shutting down or restarting. "
        "Say or type 'help' to hear this list again."
    )


def register_windows_skills(registry: SkillRegistry, dry_run: bool = False) -> None:
    def _clock(text: str) -> str:
        return speak_clock(text)

    def _stats(_: str) -> str:
        return speak_system_stats()

    def _open(text: str) -> str:
        return open_target(text, dry_run=dry_run)

    def _media(text: str) -> str:
        return media_action(text, dry_run=dry_run)

    registry.register(
        Skill(
            name="clock",
            description="Speak the current local time and date.",
            triggers=[
                r"(?:what(?:s| is)? )?(?:the |current |todays )?(?:time|date|day)"
                r"(?: and (?:the )?(?:time|date|day))?(?: is it| it is)?(?: today| right now)?",
            ],
            handler=_clock,
        )
    )
    registry.register(
        Skill(
            name="system_stats",
            description="Report CPU, memory, and battery if present.",
            triggers=[
                r"(?:(?:what(?:s| is)) )?(?:my |the )?(?:system stats|cpu usage|memory usage|battery status|computer status)",
                r"how much ram(?: am i using| is being used| is used)?",
            ],
            handler=_stats,
        )
    )
    registry.register(
        Skill(
            name="open_app",
            description="Open an allowlisted Windows app or site.",
            triggers=[
                r"open(?: up)?(?: (?:the|my|a|an))? (?:" + "|".join(_OPEN_TARGETS) + r")(?: app| application)?",
            ],
            handler=_open,
        )
    )
    registry.register(
        Skill(
            name="media_control",
            description="Volume keys or lock the workstation. No files are touched.",
            triggers=[phrase for phrase, _ in _MEDIA_PHRASES],
            handler=_media,
        )
    )

    registry.register(
        Skill(
            name="help",
            description="List built-in commands and assistant capabilities.",
            triggers=["help", "help me", "what can you do", "list commands", "show commands"],
            handler=_help_response,
        )
    )
    registry.register(
        Skill(
            name="web_search",
            description="Open a browser search for a user-provided query.",
            triggers=[
                r"(?:search google for|google search for|open a search for) .+",
            ],
            handler=lambda text: search_web(text, dry_run=dry_run),
        )
    )
