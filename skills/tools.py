"""Actions the local model may request. Risky ones need a spoken or typed yes.

There is deliberately no tool for running commands or deleting files.
"""

import json
import logging
import os
import subprocess
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit, urlunsplit

from skills.windows_basic import (
    _is_windows, _spawn, media_action, open_target, search_web, speak_system_stats, user_folder,
)

BASE_DIR = Path(__file__).resolve().parent.parent
_FOLDERS = ("Desktop", "Documents", "Downloads", "Pictures")
# Opening one of these only displays it. Programs and scripts are left out on purpose.
_SAFE_TYPES = {".txt", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".mp3", ".mp4", ".wav", ".docx", ".xlsx", ".pptx", ".md", ".csv"}
_BUILT_IN = ("notepad", "calculator", "chrome", "file explorer", "task manager", "control panel", "settings", "downloads", "youtube", "google")
_PROCESSES = {
    "chrome": "chrome.exe", "notepad": "notepad.exe", "calculator": "CalculatorApp.exe",
    "discord": "Discord.exe", "spotify": "Spotify.exe", "steam": "steam.exe",
    "roblox studio": "RobloxStudioBeta.exe",
}
_MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1}


def _validated_web_url(value: str) -> str | None:
    """Return a normalized HTTP(S) URL, rejecting malformed or deceptive inputs."""
    candidate = str(value or "").strip()
    if not candidate or any(ord(char) < 32 or char.isspace() for char in candidate):
        return None
    if "://" not in candidate:
        # Do not reinterpret explicit non-web URI schemes as host names.
        possible_scheme = candidate.split(":", 1)[0].lower()
        if possible_scheme in {"javascript", "data", "file", "ftp", "mailto"}:
            return None
        candidate = "https://" + candidate
    try:
        parsed = urlsplit(candidate)
        # Accessing .port also validates malformed port strings.
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"}:
        return None
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        return None
    if "\\" in parsed.netloc:
        return None
    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        return None
    return urlunsplit((
        parsed.scheme.lower(),
        parsed.netloc,
        parsed.path or "/",
        parsed.query,
        parsed.fragment,
    ))


@dataclass
class Tool:
    name: str
    description: str
    params: dict  # name -> (JSON type, description, required)
    run: Callable[[dict], str]
    confirm: Optional[str] = None  # what to ask permission for

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": t, "description": d} for k, (t, d, _) in self.params.items()},
                "required": [k for k, (_, _, needed) in self.params.items() if needed],
            },
        }}


class ToolBox:
    def __init__(self, timers, ask: Callable[[str], bool], dry_run: bool = False, base_dir: Path = BASE_DIR) -> None:
        self.timers = timers
        self.ask = ask
        self.dry_run = dry_run
        self.base_dir = base_dir
        self.logger = logging.getLogger("jarvis.tools")
        self.sources: list[str] = []  # links behind the last web_results call
        self._tools = {tool.name: tool for tool in self._build()}

    def schemas(self) -> list[dict]:
        return [tool.schema() for tool in self._tools.values()]

    def run(self, name: str, args: dict) -> str:
        tool = self._tools.get(name)
        if tool is None:
            return f"There is no tool called {name}."
        args = args if isinstance(args, dict) else {}
        missing = [k for k, (_, _, needed) in tool.params.items() if needed and args.get(k) in (None, "")]
        if missing:
            return f"Missing information: {', '.join(missing)}."
        # Do not write arbitrary model arguments, notes, search terms, URLs, or
        # private file paths into the log. The tool name is enough for auditing.
        self.logger.info("Tool requested: %s", name)
        if self.dry_run:
            return f"Dry run. I would run {name}."
        if tool.confirm:
            question = tool.confirm.format(**{k: args.get(k, "") for k in tool.params})
            if not self.ask(question):
                return "The user did not give permission, so nothing was done."
        try:
            return tool.run(args)
        except Exception:
            # Keep the detailed exception in the local log, but do not echo
            # potentially sensitive paths or argument content into the chat.
            self.logger.exception("Tool %s failed.", name)
            return "That action failed. Check the local Jarvis log for details."

    # --- individual tools -------------------------------------------------
    def _user_apps(self) -> dict:
        try:
            data = json.loads((self.base_dir / "apps.json").read_text(encoding="utf-8-sig"))
            return {str(k).lower(): str(v) for k, v in data.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, AttributeError) as exc:
            self.logger.warning("Could not read apps.json: %s", exc)
            return {}

    def _open_app(self, args: dict) -> str:
        name = str(args["name"]).strip().lower()
        apps = self._user_apps()
        if name in apps:
            os.startfile(os.path.expandvars(apps[name]))
            return f"Opened {name}."
        if name in _BUILT_IN:
            return open_target(f"open {name}")
        return f"I don't have {name}. Available: {', '.join([*_BUILT_IN, *apps])}."

    def _web_results(self, args: dict) -> str:
        from ddgs import DDGS

        def find(**extra):
            found = DDGS(timeout=8).text(str(args["query"]), region="us-en", max_results=10, **extra)
            # Some engines return their own redirect paths ("/go/..."), which can't be opened.
            return found, [r for r in found if str(r.get("href", "")).startswith("http")]

        results, linked = find()
        if not linked:
            try:
                results, linked = find(backend="duckduckgo")
            except Exception:
                pass  # keep the first results, just without links
        results = (linked or results)[:6]
        if not results:
            return "The search returned nothing."
        self.sources = [r["href"] for r in linked[:3]]
        return "\n\n".join(
            f"{number}. {r.get('title', '')}\n{str(r.get('body', ''))[:500]}"
            for number, r in enumerate(results, 1)
        )

    def _open_website(self, args: dict) -> str:
        url = _validated_web_url(str(args.get("url", "")))
        if not url:
            return "I couldn't open that address. Use a valid HTTP or HTTPS web address."
        webbrowser.open(url)
        return f"Opened {url}."

    def _close_app(self, args: dict) -> str:
        name = str(args["name"]).strip().lower()
        process = _PROCESSES.get(name)
        if process is None:
            return f"I can only close: {', '.join(_PROCESSES)}."
        # No /F, so the app is asked to close and can still prompt you to save.
        done = subprocess.run(["taskkill", "/IM", process], capture_output=True, timeout=15)
        return f"Asked {name} to close." if done.returncode == 0 else f"I couldn't close {name}."

    def _power(self, flag: str, word: str) -> str:
        done = subprocess.run(["shutdown", flag, "/t", "30"], capture_output=True, timeout=15)
        if done.returncode != 0:
            return f"Windows refused to {word}."
        return f"The PC will {word} in 30 seconds. Say cancel shutdown to stop it."

    def _cancel_power(self, _: dict) -> str:
        done = subprocess.run(["shutdown", "/a"], capture_output=True, timeout=15)
        return "Shutdown cancelled." if done.returncode == 0 else "No shutdown was waiting."

    def _set_volume(self, args: dict) -> str:
        # Only these four. Anything else (such as "lock the pc") is refused.
        actions = {"up": "volume up", "down": "volume down", "mute": "mute", "unmute": "unmute"}
        action = actions.get(str(args["action"]).strip().lower())
        return media_action(action) if action else "Volume can go up, down, mute or unmute."

    def _media_key(self, args: dict) -> str:
        key = _MEDIA_KEYS.get(str(args["action"]))
        if key is None or not _is_windows():
            return "I couldn't control playback."
        import ctypes

        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)
        return "Done."

    def _screenshot(self, _: dict) -> str:
        from PIL import ImageGrab

        folder = user_folder("Pictures") / "Jarvis"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"screenshot_{datetime.now():%Y%m%d_%H%M%S}.png"
        ImageGrab.grab().save(path)
        return f"Screenshot saved to {path}."

    def _add_note(self, args: dict) -> str:
        path = self.base_dir / "data" / "notes.txt"
        path.parent.mkdir(exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(f"{datetime.now():%Y-%m-%d %H:%M}  {' '.join(str(args['text']).split())}\n")
        return "Note saved."

    def _read_notes(self, _: dict) -> str:
        path = self.base_dir / "data" / "notes.txt"
        if not path.is_file():
            return "There are no notes yet."
        return "\n".join(path.read_text(encoding="utf-8").splitlines()[-10:])

    def _find_files(self, args: dict) -> str:
        wanted = str(args["name"]).lower()
        found: list[str] = []
        stop_at = time.monotonic() + 5
        for folder in _FOLDERS:
            for root, dirs, files in os.walk(user_folder(folder)):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"node_modules", "venv"}]
                found += [os.path.join(root, f) for f in files if wanted in f.lower()]
                if len(found) >= 10 or time.monotonic() > stop_at:
                    return "\n".join(found[:10]) or "I stopped searching before finding it."
        return "\n".join(found) or "No matching files."

    def _open_file(self, args: dict) -> str:
        path = Path(str(args["path"])).resolve()
        allowed = any(path.is_relative_to(user_folder(f).resolve()) for f in _FOLDERS)
        if not allowed or path.suffix.lower() not in _SAFE_TYPES or not path.is_file():
            return "I only open documents, pictures, audio and video in your usual folders."
        os.startfile(path)
        return f"Opened {path.name}."

    def _set_timer(self, args: dict) -> str:
        minutes = float(args["minutes"])
        if not 0 < minutes <= 1440:
            return "A timer can be up to 24 hours."
        reminder = str(args.get("reminder") or "").strip()
        self.timers.start(int(minutes * 60), f"Reminder: {reminder}." if reminder else "Your timer is done.")
        return f"Timer set for {minutes:g} minutes."

    def _build(self) -> list[Tool]:
        def text(description, required=True):
            return ("string", description, required)

        apps = ", ".join([*_BUILT_IN, *self._user_apps()])
        return [
            Tool("open_app", f"Open an app. Available: {apps}.", {"name": text("app name")}, self._open_app),
            Tool("open_website", "Open a web page.", {"url": text("web address")}, self._open_website),
            Tool("web_results", "Search the web and read the top results. Use for current facts.",
                 {"query": text("search words")}, self._web_results),
            Tool("search_web", "Only open a search page in the browser.",
                 {"query": text("search words")}, lambda a: search_web(f"search for {a['query']}")),
            Tool("system_stats", "CPU, memory, disk and battery.", {}, lambda a: speak_system_stats()),
            Tool("set_volume", "Change the volume.", {"action": text("up, down, mute or unmute")},
                 self._set_volume),
            Tool("media_key", "Control music or video.", {"action": text("play_pause, next or previous")}, self._media_key),
            Tool("take_screenshot", "Save a screenshot.", {}, self._screenshot),
            Tool("add_note", "Save a note for the user.", {"text": text("the note")}, self._add_note),
            Tool("read_notes", "Read the latest notes.", {}, self._read_notes),
            Tool("find_files", "Find files by part of their name.", {"name": text("part of the file name")}, self._find_files),
            Tool("open_file", "Open a file that find_files returned.", {"path": text("full path")}, self._open_file),
            Tool("set_timer", "Set a timer or reminder.",
                 {"minutes": ("number", "minutes from now", True), "reminder": text("what to remind", False)}, self._set_timer),
            Tool("cancel_shutdown", "Cancel a waiting shutdown or restart.", {}, self._cancel_power),
            Tool("lock_pc", "Lock the screen.", {}, lambda a: media_action("lock the computer"), confirm="lock the PC"),
            Tool("close_app", "Ask an app to close.", {"name": text("app name")}, self._close_app, confirm="close {name}"),
            Tool("shutdown_pc", "Shut down the PC.", {}, lambda a: self._power("/s", "shut down"), confirm="shut down the PC"),
            Tool("restart_pc", "Restart the PC.", {}, lambda a: self._power("/r", "restart"), confirm="restart the PC"),
        ]
