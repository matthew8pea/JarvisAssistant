"""Lets your phone ask this PC's local model. It only chats: it can't control the PC."""
import hmac
import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

PORT = 8765


def address() -> str:
    """This PC's address on the local network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.168.255.255", 1))  # sends nothing
            return probe.getsockname()[0]
        except OSError:
            return "unknown"


def start(config, password: str, port: int = PORT):
    """Serve POST /ask in the background. No password means no server."""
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
                if self.path != "/ask" or not 0 < size <= 100_000:
                    return self.reply(400, {"error": "bad request"})
                body = json.loads(self.rfile.read(size))
                messages = body["messages"]
                system = {"role": "system", "content": "You are Jarvis, a concise voice assistant. Answer in plain text. "
                          + str(body.get("persona", ""))[:2000]}
                result = requests.post(f"{config.ollama_base_url}/api/chat", timeout=110, stream=True, json={
                    "model": config.ollama_model, "stream": True, "think": False,
                    "messages": [system] + [m for m in messages if m.get("role") != "system"],
                    "options": {"num_ctx": config.ollama_num_ctx}})
                result.raise_for_status()
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()  # no length: the reply ends when the connection closes
                for line in result.iter_lines():
                    if line:
                        part = json.loads(line)
                        out = {"delta": part.get("message", {}).get("content", ""), "done": part.get("done", False)}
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
