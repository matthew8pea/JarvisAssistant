"""Settings window. Saves choices to .env, which is read at startup."""
import io
import os
import subprocess
import sys
import tkinter as tk
from contextlib import redirect_stdout
from pathlib import Path
from tkinter import ttk

import requests

from audio.kokoro_voice import VOICES

ENV = Path(__file__).resolve().parent.parent / ".env"
KEYS = {"Off": 0, **{f"F{n}": 0x6F + n for n in range(6, 13)}, "Right Ctrl": 0xA3}


def models(url: str) -> list:
    try:
        return [m["name"] for m in requests.get(f"{url}/api/tags", timeout=2).json()["models"]]
    except (requests.RequestException, ValueError, KeyError):
        return []


def gemini_models() -> list:
    """Chat models this key can use. The box also accepts a typed name."""
    key = os.getenv("GEMINI_API_KEY", "")
    try:
        data = requests.get("https://generativelanguage.googleapis.com/v1beta/openai/models",
                            headers={"Authorization": f"Bearer {key}"}, timeout=5).json()["data"] if key else []
        names = [m["id"].removeprefix("models/") for m in data]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        names = []
    skip = ("embedding", "image", "tts", "audio", "live", "robotics")
    chat = [n for n in names if n.startswith("gemini") and not any(w in n for w in skip)]
    return sorted(chat, reverse=True) or ["gemini-3.8-flash"]


def microphones() -> list:
    try:
        import sounddevice as sd

        return sorted({d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0})
    except Exception:
        return []


def save(values: dict, path: Path = ENV) -> None:
    from dotenv import set_key

    path.touch(exist_ok=True)
    for key, value in values.items():
        set_key(str(path), key, value)
        os.environ[key] = value  # so a restarted Jarvis doesn't inherit the old value


def show_microphone_test(parent):
    from audio.diagnostics import test_microphones

    report = io.StringIO()
    with redirect_stdout(report):
        test_microphones()
    window = tk.Toplevel(parent)
    window.title("Microphone test")
    box = tk.Text(window, width=90, height=28)
    box.insert("1.0", report.getvalue())
    box.pack(fill="both", expand=True)


def open_settings(root, config, restart):
    window = tk.Toplevel(root)
    window.title("Settings")
    installed = models(config.ollama_base_url)
    rows = (
        ("Model", "OLLAMA_MODEL", config.ollama_model, installed),
        ("Screen model", "VISION_MODEL", os.getenv("VISION_MODEL", "llava"), installed),
        ("Context size", "OLLAMA_NUM_CTX", str(config.ollama_num_ctx), ["4096", "8192", "16384"]),
        ("Microphone (blank = auto)", "MIC_DEVICE", config.mic_device, [""] + microphones()),
        ("Voice (off = Windows)", "KOKORO_VOICE", config.kokoro_voice, VOICES),
        ("Talk hotkey", "PTT_KEY", config.ptt_key, list(KEYS)),
        ("Weather city (blank = auto)", "WEATHER_CITY", os.getenv("WEATHER_CITY", ""), []),
        ("Personality (blank = classic Jarvis)", "PERSONALITY", os.getenv("PERSONALITY", ""), []),
        ("Gemini API key", "GEMINI_API_KEY", os.getenv("GEMINI_API_KEY", ""), []),
        ("Gemini model", "GEMINI_MODEL", os.getenv("GEMINI_MODEL", "gemini-3.8-flash"), gemini_models()),
    )
    boxes = {}
    for row, (label, key, current, choices) in enumerate(rows):
        tk.Label(window, text=label).grid(row=row, column=0, sticky="w", padx=10, pady=4)
        boxes[key] = ttk.Combobox(window, values=choices, width=40)
        boxes[key].set(current)
        if key == "GEMINI_API_KEY":
            boxes[key].configure(show="*")  # hidden on screen
        boxes[key].grid(row=row, column=1, padx=10, pady=4)

    def apply():
        save({key: box.get().strip() for key, box in boxes.items()})
        restart()

    tk.Button(window, text="Test microphones", command=lambda: show_microphone_test(window)).grid(
        row=len(rows) + 1, column=0, columnspan=2, pady=(0, 10))
    tk.Button(window, text="Save and restart", command=apply).grid(row=len(rows), column=0, columnspan=2, pady=10)
    return window


def relaunch() -> None:
    subprocess.Popen([sys.executable, str(ENV.parent / "app.py")], cwd=ENV.parent)
