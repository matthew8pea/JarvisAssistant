"""Weather from Open-Meteo (free, no key)."""
import os
import re
import subprocess
import sys

import requests

from audio.phrases import normalize_text
from skills.registry import Skill
from skills.tools import Tool

_SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy",
        51: "drizzling", 53: "drizzling", 55: "drizzling", 61: "light rain", 63: "rain", 65: "heavy rain",
        71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers",
        82: "heavy showers", 95: "thunderstorms"}
_WHEN = r"(?: (?:today|tonight|tomorrow))?"
TRIGGERS = [
    rf"(?:(?:what|how)(?:s| is) )?(?:the )?(?:weather|forecast)(?: like)?{_WHEN}(?: in [a-z ]+?)?{_WHEN}",
    rf"(?:will it|is it going to|is it) (?:rain|snow|raining|snowing){_WHEN}",
]


def find_place(name: str):
    """'verona pennsylvania' works: trailing words are matched to the state or country."""
    words = name.replace(",", " ").split()
    for size in range(len(words), 0, -1):
        city, region = " ".join(words[:size]), " ".join(words[size:]).lower()
        found = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": city, "count": 20}, timeout=8).json().get("results") or []
        for place in found:
            if not region or region in f"{place.get('admin1', '')} {place.get('country', '')}".lower():
                return place
    return None


_WINDOWS_LOCATION = """
Add-Type -AssemblyName System.Device
$w = New-Object System.Device.Location.GeoCoordinateWatcher
$w.Start()
for ($i = 0; $i -lt 80 -and $w.Position.Location.IsUnknown -and $w.Permission -ne 'Denied'; $i++) { Start-Sleep -Milliseconds 100 }
$p = $w.Position.Location
if (-not $p.IsUnknown) { $c = [Globalization.CultureInfo]::InvariantCulture; $p.Latitude.ToString($c) + ' ' + $p.Longitude.ToString($c) }
"""


def current_location():
    """Windows location if it's allowed, otherwise a rough guess from the internet address."""
    if sys.platform == "win32":
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", _WINDOWS_LOCATION], capture_output=True,
                                 text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW).stdout.split()
            return {"name": "your area", "latitude": float(out[0]), "longitude": float(out[1])}
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            pass
    found = requests.get("https://ipapi.co/json/", timeout=8).json()
    if "latitude" not in found:
        return None
    return {"name": f"{found.get('city') or 'your area'} (estimated)",
            "latitude": found["latitude"], "longitude": found["longitude"]}


def weather(city: str, tomorrow: bool = False) -> str:
    city = city.strip() or os.getenv("WEATHER_CITY", "").strip()
    try:
        place = find_place(city) if city else current_location()
        if not place:
            return (f"I couldn't find a place called {city}." if city
                    else "I couldn't work out where you are. Set your city in Settings.")
        data = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
            "temperature_unit": "fahrenheit", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        }).json()
        day, now, i = data["daily"], data["current"], int(tomorrow)
        outlook = (f"a high of {round(day['temperature_2m_max'][i])}, a low of "
                   f"{round(day['temperature_2m_min'][i])}, and a {day['precipitation_probability_max'][i]} "
                   "percent chance of rain or snow")
        if tomorrow:
            sky = _SKY.get(day["weather_code"][1], "mixed weather")
            return f"Tomorrow in {place['name']}: {sky}, with {outlook}."
        sky = _SKY.get(now["weather_code"], "mixed weather")
        return (f"In {place['name']} it's {round(now['temperature_2m'])} degrees and {sky}, feeling like "
                f"{round(now['apparent_temperature'])}. Today has {outlook}.")
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return "I couldn't get the weather right now."


def register_weather(skills, toolbox) -> None:
    def command(text):
        normal = normalize_text(text)
        match = re.search(r"\bin ([a-z ]+)", normal)
        city = re.sub(r"(?: (?:today|tonight|tomorrow|please|thanks|jarvis))+$", "", match[1]) if match else ""
        return weather(city, "tomorrow" in normal)

    skills.register(Skill("weather", "Current weather and forecast.", TRIGGERS, command))
    toolbox._tools["weather"] = Tool(
        "weather", "Get the weather now or tomorrow.",
        {"city": ("string", "city, or empty for the user's own", False),
         "day": ("string", "today or tomorrow", False)},
        lambda a: weather(str(a.get("city") or ""), a.get("day") == "tomorrow"))
