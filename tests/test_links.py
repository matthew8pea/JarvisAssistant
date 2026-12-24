import sys
import types

from skills.timers import TimerManager
from skills.tools import ToolBox


def test_redirect_paths_are_not_shown_as_sources(monkeypatch):
    class Search:
        def __init__(self, **_):
            pass

        def text(self, query, **kwargs):
            if kwargs.get("backend") == "duckduckgo":
                return [{"title": "B", "body": "b", "href": "https://example.com/b"}]
            return [{"title": "A", "body": "a", "href": "/go/v1/abc"}]

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=Search))
    toolbox = ToolBox(TimerManager(print), ask=lambda _: False)
    toolbox.run("web_results", {"query": "x"})
    assert toolbox.sources == ["https://example.com/b"]
