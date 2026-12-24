import types

import skills.weather as weather
from skills.registry import SkillRegistry


def test_weather_commands(monkeypatch):
    place = {"results": [{"name": "Austin", "admin1": "Texas", "latitude": 1, "longitude": 2}]}
    forecast = {"current": {"temperature_2m": 50.2, "apparent_temperature": 47, "weather_code": 3},
                "daily": {"weather_code": [3, 61], "temperature_2m_max": [55, 60],
                          "temperature_2m_min": [40, 41], "precipitation_probability_max": [10, 80]}}
    monkeypatch.setattr(weather.requests, "get", lambda url, **kw: types.SimpleNamespace(
        json=lambda: place if "geocoding" in url else forecast))
    skills = SkillRegistry()
    weather.register_weather(skills, types.SimpleNamespace(_tools={}))
    assert "light rain" in skills.match_and_run("What's the weather in Austin Texas tomorrow?")
    monkeypatch.setenv("WEATHER_CITY", "Austin")
    assert "50 degrees" in skills.match_and_run("how's the weather")
    assert skills.match_and_run("is it going to rain")
    assert skills.match_and_run("write a story about the weather") is None


def test_blank_city_uses_current_location(monkeypatch):
    monkeypatch.delenv("WEATHER_CITY", raising=False)
    monkeypatch.setattr(weather.sys, "platform", "linux")
    reply = {"latitude": 1, "longitude": 2, "city": "Dallas"}
    monkeypatch.setattr(weather.requests, "get", lambda url, **kw: types.SimpleNamespace(json=lambda: reply))
    assert weather.current_location()["name"] == "Dallas (estimated)"
