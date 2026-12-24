import sys
import types

import skills.extras as extras


def test_screen_goes_to_gemini_only_when_ticked(monkeypatch):
    urls = []
    image = types.SimpleNamespace(convert=lambda _: image, thumbnail=lambda _: None,
                                  save=lambda data, _: data.write(b"x"))
    pil = types.SimpleNamespace(ImageGrab=types.SimpleNamespace(grab=lambda: image))
    monkeypatch.setitem(sys.modules, "PIL", pil)

    def post(url, **kwargs):
        urls.append(url)
        body = {"choices": [{"message": {"content": "cloud"}}], "message": {"content": "local"}}
        return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr(extras.requests, "post", post)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    brain = types.SimpleNamespace(use_cloud=True, base_url="http://local", timeout_seconds=10)
    assert extras.look_at_screen(brain, "what is on my screen") == "cloud"
    brain.use_cloud = False
    assert extras.look_at_screen(brain, "what is on my screen") == "local"
    assert urls[-1].startswith("http://local")
