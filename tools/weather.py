"""Weather from the Open-Meteo geocoding and forecast APIs (no API key needed)."""
from __future__ import annotations

from ai.tool_registry import Tool
from tools.common import ToolError, http_get_json

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    56: "Light freezing drizzle", 57: "Dense freezing drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    66: "Light freezing rain", 67: "Heavy freezing rain",
    71: "Slight snowfall", 73: "Moderate snowfall", 75: "Heavy snowfall", 77: "Snow grains",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}


def describe_code(code) -> str:
    return WMO_CODES.get(code, "Unknown conditions")


def geocode(location: str) -> dict:
    parts = [p.strip() for p in location.split(",") if p.strip()]
    if not parts:
        raise ToolError("Please give a place name.")
    data = http_get_json(GEOCODE_URL, {"name": parts[0], "count": 10, "language": "en", "format": "json"})
    results = data.get("results") or []
    if len(parts) > 1:  # "Indore, India" or "Paris, Texas": prefer results matching the qualifier
        qualifier = parts[1].lower()
        preferred = [
            r for r in results
            if qualifier in (r.get("country") or "").lower()
            or qualifier in (r.get("admin1") or "").lower()
            or qualifier == (r.get("country_code") or "").lower()
        ]
        results = preferred or results
    if not results:
        raise ToolError(f"I could not find a place called '{location}'. Check the spelling or add the country.")
    place = results[0]
    return {
        "name": place.get("name"),
        "region": place.get("admin1"),
        "country": place.get("country"),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "timezone": place.get("timezone"),
    }


def get_weather(location: str, forecast_days: int = 3) -> dict:
    place = geocode(location)
    data = http_get_json(
        FORECAST_URL,
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,"
                       "wind_speed_10m,precipitation",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": forecast_days,
        },
    )
    current = data.get("current")
    daily = data.get("daily")
    if not current or not daily:
        raise ToolError("The weather service returned incomplete data.")
    forecast = []
    for i, day in enumerate(daily.get("time", [])):
        forecast.append({
            "date": day,
            "condition": describe_code(daily["weather_code"][i]),
            "max_c": daily["temperature_2m_max"][i],
            "min_c": daily["temperature_2m_min"][i],
            "rain_chance_percent": (daily.get("precipitation_probability_max") or [None] * (i + 1))[i],
        })
    return {
        "location": ", ".join(x for x in (place["name"], place["region"], place["country"]) if x),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "observed_at": current.get("time"),
        "current": {
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "humidity_percent": current.get("relative_humidity_2m"),
            "wind_kmh": current.get("wind_speed_10m"),
            "precipitation_mm": current.get("precipitation"),
            "condition": describe_code(current.get("weather_code")),
        },
        "forecast": forecast,
        "source": "Open-Meteo",
    }


TOOLS = [
    Tool(
        name="get_weather",
        func=get_weather,
        category="weather",
        label="Weather",
        activity="Calling the Open-Meteo weather API",
        description=(
            "Get the current weather (temperature, feels-like, humidity, wind, conditions) and a daily forecast "
            "for a city or place. Add the country when the name is ambiguous, e.g. 'Indore, India'."
        ),
        parameters={
            "properties": {
                "location": {"type": "string", "maxLength": 100, "description": "City or place name."},
                "forecast_days": {"type": "integer", "minimum": 1, "maximum": 7,
                                  "description": "Days of forecast including today (1-7). Default 3."},
            },
            "required": ["location"],
        },
    )
]
