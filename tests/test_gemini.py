import json

import brain.gemini as gemini
from skills.timers import TimerManager
from skills.tools import ToolBox


def test_gemini_only_gets_what_was_said_to_it(monkeypatch):
    sent = []

    class Reply:
        status_code = 200

        def __init__(self, message):
            self.message = message

        def raise_for_status(self):
            pass

        def iter_lines(self):
            return [b"data: " + json.dumps({"choices": [{"delta": self.message}]}).encode(), b"data: [DONE]"]

    replies = [{"tool_calls": [{"id": "a", "function": {"name": "list_timers", "arguments": "{}"}}]},
               {"content": "No timers."}]
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini.requests, "post", lambda url, **kw: (sent.append(kw["json"]), Reply(replies.pop(0)))[1])
    brain = gemini.HybridBrain("http://x", "m")
    brain.toolbox = ToolBox(TimerManager(print), ask=lambda _: False)
    brain._remember("user", "private local chat")
    brain._remember("assistant", "ok")
    brain.use_cloud = True
    assert brain.think("any timers running") == "No timers."
    assert "private local chat" not in str(sent)
    assert sent[1]["messages"][-1]["tool_call_id"] == "a"
    assert "read_notes" not in str(sent[0]["tools"])


def test_busy_server_is_retried(monkeypatch):
    codes = [503, 200]

    class Reply:
        def __init__(self):
            self.status_code = codes.pop(0)

        def raise_for_status(self):
            pass

        def iter_lines(self):
            return [b'data: {"choices": [{"delta": {"content": "Hi."}}]}']

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini.requests, "post", lambda url, **kw: Reply())
    monkeypatch.setattr(gemini.time, "sleep", lambda _: None)
    brain = gemini.HybridBrain("http://x", "m")
    brain.use_cloud = True
    assert brain.think("hello") == "Hi."
    assert codes == []
