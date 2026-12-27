"""Lets your phone ask this PC's local model, and run a fixed list of PC commands."""
import hmac
import json
import os
import socket
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

from brain.auto_search import auto_query
from brain.ollama_brain import _web_note
from skills.tools import ToolBox, _validated_web_url
from skills.windows_basic import media_action

PORT = 8765
_MEDIA = ("play_pause", "next", "previous")
_VOLUME = {"volume_up": "up", "volume_down": "down", "mute": "mute", "unmute": "unmute"}


def set_level(value) -> str:
    """Set the PC's main volume, 0 to 100."""
    try:
        level = max(0, min(100, int(str(value).strip().rstrip("%"))))
    except ValueError:
        return "Give a volume from 0 to 100."
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()  # each request runs on its own thread
        speakers = AudioUtilities.GetSpeakers()
        volume = getattr(speakers, "EndpointVolume", None)
        if volume is None:  # older pycaw
            from ctypes import POINTER, cast
            from pycaw.pycaw import IAudioEndpointVolume

            raw = speakers.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
            volume = cast(raw, POINTER(IAudioEndpointVolume))
        volume.SetMasterVolumeLevelScalar(level / 100, None)
    except (ImportError, OSError):
        return "I couldn't set the PC volume."
    return f"PC volume set to {level} percent."


def open_link(value: str, dry_run: bool) -> str:
    url = _validated_web_url(value)  # http and https only
    if not url:
        return "That isn't a web link."
    if dry_run:
        return "Dry run. I would open the link."
    return "Opened the link." if webbrowser.open(url) else "I couldn't open the link."


def copy_text(value: str, dry_run: bool) -> str:
    if not value:
        return "There was nothing to copy."
    if dry_run:
        return "Dry run. I would copy the text."
    try:
        # clip.exe ships with Windows. It only puts its input on the clipboard.
        subprocess.run(["clip"], input=value.encode("utf-16"), check=True, timeout=10,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return "I couldn't copy that."
    return "Copied to the clipboard."


def command(toolbox, action: str, value: str) -> str:
    """Run one allowed action. Anything not listed here is refused."""
    if action in _MEDIA:
        return toolbox.run("media_key", {"action": action})
    if action in _VOLUME:
        return toolbox.run("set_volume", {"action": _VOLUME[action]})
    if action == "set_volume":
        return "Dry run. I would set the volume." if toolbox.dry_run else set_level(value)
    if action == "open_app":
        return toolbox.run("open_app", {"name": value})
    if action == "close_app":
        if toolbox.dry_run:
            return "Dry run. I would close the app."
        # The request itself is the permission. Only the apps in _PROCESSES, and without forcing.
        return toolbox._close_app({"name": value})
    if action == "lock_pc":
        # Allowed without a yes at the PC: it only secures it.
        return media_action("lock the computer", dry_run=toolbox.dry_run)
    if action == "system_stats":
        return toolbox.run("system_stats", {})
    if action == "open_link":
        return open_link(value, toolbox.dry_run)
    if action == "copy_text":
        return copy_text(value, toolbox.dry_run)
    return "The PC doesn't allow that."


def address() -> str:
    """This PC's address on the local network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.168.255.255", 1))  # sends nothing
            return probe.getsockname()[0]
        except OSError:
            return "unknown"


def start(config, password: str, port: int = PORT):
    """Serve POST /ask and /command in the background. No password means no server."""
    if not password:
        return None

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *args):
            pass

        def reply(self, status, data):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            given = self.headers.get("X-Jarvis-Password", "").encode("latin-1", "replace")
            if not hmac.compare_digest(given, password.encode()):
                return self.reply(401, {"error": "wrong password"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if self.path not in ("/ask", "/command") or not 0 < size <= 100_000:
                    return self.reply(400, {"error": "bad request"})
                body = json.loads(self.rfile.read(size))
                if self.path == "/command":
                    # A new ToolBox each time, so edits to apps.json apply at once.
                    toolbox = ToolBox(None, lambda question: False, dry_run=config.dry_run)
                    said = command(toolbox, str(body.get("action", "")), str(body.get("value", "")))
                    return self.reply(200, {"said": said})
                query, sources = str(body.get("search", "")).strip()[:500], []
                asked = bool(query)
                if not asked:
                    messages = body["messages"]
                    said = [str(m.get("content", "")) for m in messages if m.get("role") == "user"]
                    query = auto_query(said[-1], said[-2] if len(said) > 1 else "", "")[:500] if said else ""
                if query:  # search here for free, then let the model sum it up
                    try:
                        toolbox = ToolBox(None, lambda question: False, dry_run=config.dry_run)
                        found = toolbox._web_results({"query": query})
                        sources = getattr(toolbox, "sources", [])
                        question = query if asked else said[-1]
                        messages = [{"role": "user", "content": f"{question}\n\n{_web_note(found)}"}]
                    except Exception:
                        if asked:
                            raise  # an explicit search that failed should say so
                        query = ""  # otherwise answer from memory
                system = {"role": "system", "content": "You are Jarvis, a concise voice assistant. Answer in plain text. "
                          + str(body.get("persona", ""))[:8000]}
                result = requests.post(f"{config.ollama_base_url}/api/chat", timeout=110, stream=True, json={
                    "model": config.ollama_model, "stream": True, "think": False,
                    "messages": [system] + [m for m in messages if m.get("role") != "system"],
                    "options": {"num_ctx": max(config.ollama_num_ctx, 8192) if query else config.ollama_num_ctx}})
                result.raise_for_status()
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()  # no length: the reply ends when the connection closes
                for line in result.iter_lines():
                    if line:
                        part = json.loads(line)
                        out = {"delta": part.get("message", {}).get("content", ""), "done": part.get("done", False)}
                        if out["done"] and sources:
                            out["sources"] = "\n".join(sources)
                        self.wfile.write(json.dumps(out).encode() + b"\n")
                        self.wfile.flush()
            except Exception as error:
                self.reply(500, {"error": str(error)[:200]})

    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    except OSError:
        return None  # the port is taken; Jarvis still runs without phone access
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
