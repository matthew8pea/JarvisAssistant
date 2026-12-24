"""Repeat, exact volume, saved timers, app discovery, clipboard and screen."""
import base64
import io
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from audio.phrases import normalize_text
from brain.gemini import URL as GEMINI_URL
from skills.registry import Skill

STOP_WORDS = {"stop", "be quiet", "quiet", "shut up"}
CLIPBOARD = re.compile(r"\bclipboard\b|\bwhat i (?:just )?copied\b|\bthis error\b", re.I)
SCREEN = re.compile(r"\b(?:on|at) (?:my|the) screen\b", re.I)
_TIME = r"(\d{1,2})(?::(\d\d))?\s*([ap])?\.?(?:m\b\.?)?"


def set_volume(level: str) -> str:
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        device = AudioUtilities.GetSpeakers()
        volume = getattr(device, "EndpointVolume", None)
        if volume is None:  # older pycaw
            from pycaw.pycaw import IAudioEndpointVolume

            face = device.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
            volume = face.QueryInterface(IAudioEndpointVolume)
        value = max(0, min(100, int(level)))
        volume.SetMasterVolumeLevelScalar(value / 100, None)
        return f"Volume set to {value} percent."
    except (ImportError, OSError) as exc:
        return f"I couldn't set the volume: {exc}"


def parse_reminder(text: str, now: datetime):
    """'remind me at 5pm to X' or 'remind me to X at 5:30'. Returns (when, task) or None."""
    text = text.lower().strip(" .!?")
    first = re.search(rf"remind me at {_TIME} to (.+)", text)
    last = re.search(rf"remind me to (.+) at {_TIME}$", text)
    if first:
        hour, minute, half, task = first.groups()
    elif last:
        task, hour, minute, half = last.groups()
    else:
        return None
    hour, minute = int(hour), int(minute or 0)
    if hour > 23 or minute > 59:
        return None
    if half:
        hours = [hour % 12 + (12 if half == "p" else 0)]
    else:  # no am or pm: take whichever comes next
        hours = [hour, hour + 12] if 1 <= hour < 12 else [hour]
    times = [now.replace(hour=h, minute=minute, second=0, microsecond=0) for h in hours]
    return min(t if t > now else t + timedelta(days=1) for t in times), task


class SavedTimers:
    """Keeps the assistant's timers on disk so they survive a restart."""

    def __init__(self, timers, path: Path) -> None:
        self.timers, self.path = timers, path
        self.lock = threading.Lock()
        self.start_now, self.announce = timers.start, timers._announce
        self.cancel_now = timers.cancel
        timers.start, timers._announce, timers.cancel = self.start, self.fired, self.cancel

    def load(self) -> list:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def save(self, items: list) -> None:
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_text(json.dumps(items), encoding="utf-8")

    def start(self, seconds: int, message: str) -> None:
        with self.lock:
            self.save(self.load() + [{"due": time.time() + seconds, "message": message}])
        self.start_now(seconds, message)

    def fired(self, message: str) -> None:
        with self.lock:
            items = self.load()
            for item in items:
                if item["message"] == message and item["due"] <= time.time() + 2:
                    items.remove(item)
                    break
            self.save(items)
        self.announce(message)

    def cancel(self, _: str = "") -> str:
        with self.lock:
            self.save([])
        return self.cancel_now()

    def restore(self) -> None:
        with self.lock:
            items = self.load()
            self.save([i for i in items if i["due"] > time.time()])
        for item in items:
            left = item["due"] - time.time()
            if left > 0:
                self.start_now(left, item["message"])
            else:
                self.announce(f"You missed this while I was closed. {item['message']}")


def start_menu_apps() -> dict:
    found = {}
    for root in (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA")):
        if root:
            for link in Path(root, "Microsoft", "Windows", "Start Menu", "Programs").rglob("*.lnk"):
                name = normalize_text(link.stem)
                if name and "uninstall" not in name:
                    found[name] = str(link)
    return found


def ask_gemini(jpeg: bytes, question: str) -> str:
    picture = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    reply = requests.post(GEMINI_URL, timeout=(10, 90),
                          headers={"Authorization": f"Bearer {os.getenv('GEMINI_API_KEY')}"},
                          json={"model": os.getenv("GEMINI_MODEL") or "gemini-3.8-flash", "messages": [{
                              "role": "user", "content": [
                                  {"type": "text", "text": question},
                                  {"type": "image_url", "image_url": {"url": picture}}]}]})
    reply.raise_for_status()
    text = (reply.json()["choices"][0]["message"].get("content") or "").strip()
    if not text:
        raise ValueError("empty reply")
    return text


def look_at_screen(brain, question: str) -> str:
    try:
        from PIL import ImageGrab

        image = ImageGrab.grab().convert("RGB")
        image.thumbnail((1280, 1280))
        data = io.BytesIO()
        image.save(data, "JPEG")
        if getattr(brain, "use_cloud", False) and os.getenv("GEMINI_API_KEY"):
            try:
                return ask_gemini(data.getvalue(), question)
            except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                brain.notice(f"Gemini couldn't see the screen ({status or type(exc).__name__}). Using the local model.")
        model = os.getenv("VISION_MODEL", "llava")
        reply = requests.post(f"{brain.base_url}/api/chat", timeout=brain.timeout_seconds, json={
            "model": model, "stream": False, "messages": [{
                "role": "user", "content": question,
                "images": [base64.b64encode(data.getvalue()).decode()]}]})
        reply.raise_for_status()
        return reply.json()["message"]["content"].strip()
    except (ImportError, OSError, requests.RequestException, ValueError, KeyError) as exc:
        return f"I couldn't look at the screen. Run 'ollama pull llava' if you haven't. ({exc})"


def register_extras(app, skills, assistant, data: Path):
    saved = SavedTimers(assistant.timers, data / "timers.json")
    skills.register(Skill("cancel_timers", "Cancel timers.",
                          [r"(?:cancel|stop|clear) (?:the |my |all )?(?:timers?|reminders?)"], saved.cancel))

    def remind_at(text):
        parsed = parse_reminder(text, datetime.now())
        if not parsed:
            return "I didn't understand that time."
        when, task = parsed
        assistant.timers.start((when - datetime.now()).total_seconds(), f"Reminder: {task}.")
        return f"Okay, I'll remind you at {when:%I:%M %p}."

    skills.register(Skill("remind_at", "Reminder at a time.",
                          [r"remind me at \d.* to .+", r"remind me to .+ at \d.*"], remind_at))
    skills.register(Skill("repeat", "Repeat the last reply.", [r"repeat that", r"say that again"],
                          lambda _: app.bridge.last or "I haven't said anything yet."))
    skills.register(Skill("volume_level", "Exact volume.",
                          [r"(?:set|turn) (?:the )?volume to \d{1,3}(?: percent)?"],
                          lambda t: "Dry run." if assistant.config.dry_run else set_volume(re.search(r"\d+", t)[0])))

    toolbox = assistant.brain.toolbox
    found, own = start_menu_apps(), toolbox._user_apps
    toolbox._user_apps = lambda: {**found, **own()}
    names = "|".join(re.escape(n) for n in sorted(toolbox._user_apps(), key=len, reverse=True) if normalize_text(n) == n)
    if names:
        skills.register(Skill("open_found", "Open an installed app.", [rf"open (?:{names})"],
                              lambda t: toolbox.run("open_app", {"name": re.search(rf"open ({names})", normalize_text(t))[1]})))
    return saved
