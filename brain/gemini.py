"""Optional Google Gemini brain. Off until the user switches it on."""
import json
import os
import time

import requests

from brain.ollama_brain import OllamaBrain, split_ready

URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
LOCAL_TOOLS = {"read_notes", "find_files"}  # their results never go to Google


def to_gemini(messages: list, system: str) -> list:
    """Turn the Ollama-style conversation into what Gemini accepts."""
    out = [{"role": "system", "content": system}]
    waiting: list = []
    for index, message in enumerate(messages[1:], 1):
        role = message["role"]
        if message.get("cloud") is False:
            continue  # said while Gemini was off, or about private text
        if role == "tool":
            out.append({"role": "tool", "tool_call_id": waiting.pop(0), "content": str(message["content"])})
        elif message.get("tool_calls"):
            answered = 0
            while index + answered + 1 < len(messages) and messages[index + answered + 1]["role"] == "tool":
                answered += 1
            calls = []
            for number, call in enumerate(message["tool_calls"][:answered]):
                function = call["function"]
                item = {"id": call.get("id") or f"call_{index}_{number}", "type": "function",
                        "function": {"name": function["name"], "arguments": json.dumps(function.get("arguments") or {})}}
                if call.get("extra_content"):  # Gemini needs its thought signature back
                    item["extra_content"] = call["extra_content"]
                calls.append(item)
            waiting = [c["id"] for c in calls]
            out.append({"role": "assistant", "content": message["content"], "tool_calls": calls})
        else:  # web results arrive as a second system message
            out.append({"role": "user" if role == "system" else role, "content": message["content"]})
    return out


class HybridBrain(OllamaBrain):
    """The local model, with Gemini for requests made while it is switched on."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.use_cloud = False
        self.is_private = lambda: False  # the app says when files or clipboard are involved
        self.plan_note = lambda: ""
        self.notice = self.logger.warning

    def _cloud_now(self) -> bool:
        return self.use_cloud and bool(os.getenv("GEMINI_API_KEY")) and not self.is_private()

    def _remember(self, role: str, content: str) -> None:
        super()._remember(role, content)
        if self._history:
            self._history[-1]["cloud"] = self._cloud_now()

    def _chat(self, payload: dict, on_chunk):
        if not self._cloud_now():
            return super()._chat(payload, on_chunk)
        # No saved facts or old chats here: only the basics and an approved plan.
        system = f"{self.system_prompt}\n\n{OllamaBrain._current_context(self)}{self.plan_note()}"
        body = {"model": os.getenv("GEMINI_MODEL") or "gemini-3.8-flash", "reasoning_effort": "low",
                "messages": to_gemini(payload["messages"], system)}
        tools = [t for t in payload.get("tools", []) if t["function"]["name"] not in LOCAL_TOOLS]
        if tools:
            body["tools"] = tools
        text, pending, calls, reason = "", "", [], ""
        try:
            for wait in (1, 3, None):  # a busy server often works a moment later
                response = requests.post(URL, json={**body, "stream": True}, timeout=(10, 90), stream=True,
                                         headers={"Authorization": f"Bearer {os.getenv('GEMINI_API_KEY')}"})
                if wait is None or response.status_code not in (500, 502, 503, 504):
                    break
                time.sleep(wait)
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith(b"data:") or line.endswith(b"[DONE]"):
                    continue
                choice = json.loads(line[5:])["choices"][0]
                reason = choice.get("finish_reason") or reason
                delta = choice.get("delta", {})
                for part in delta.get("tool_calls") or []:
                    function = part.get("function", {})
                    if function.get("name"):  # a new call; later pieces only add arguments
                        calls.append({"id": part.get("id"), "extra_content": part.get("extra_content"),
                                      "function": {"name": function["name"], "arguments": ""}})
                    calls[-1]["function"]["arguments"] += function.get("arguments") or ""
                token = delta.get("content") or ""
                text += token
                pending += token
                ready, pending = split_ready(pending)
                if ready and on_chunk is not None and on_chunk(ready) is False:
                    return text, []  # interrupted, so do not run anything
            for call in calls:
                call["function"]["arguments"] = json.loads(call["function"]["arguments"] or "{}")
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            problem = status or type(exc).__name__
            if text:  # part was already spoken, so don't start over
                self.notice(f"Gemini stopped partway ({problem}).")
                return text, []
            self.notice(f"Gemini didn't answer ({problem}). Using the local model.")
            return super()._chat(payload, on_chunk)
        if reason and reason.lower() not in ("stop", "tool_calls"):
            self.notice(f"Gemini cut that answer off (reason: {reason}).")
        rest = pending.strip()
        if rest and on_chunk is not None and on_chunk(rest) is False:
            return text, []
        return text, calls
