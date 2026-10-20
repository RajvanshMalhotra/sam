"""Weather where the car is going, for the trip briefing: Open-Meteo (free, no key), so the screen and Sam say the
forecast itself, never a guess from a web page."""
import logging

import httpx

log = logging.getLogger(__name__)
URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather codes → (Hindi for Sam to say, English for the screen)
_CODES = [((0,), "साफ़ मौसम", "Clear"), ((1, 2), "हल्के बादल", "Partly cloudy"), ((3,), "बादल", "Cloudy"),
          ((45, 48), "कोहरा", "Fog"), ((51, 53, 55, 56, 57), "हल्की बूँदाबाँदी", "Drizzle"),
          ((61, 63, 80, 81), "बारिश", "Rain"), ((65, 82), "तेज़ बारिश", "Heavy rain"),
          ((66, 67, 71, 73, 75, 77, 85, 86), "बर्फ़बारी", "Snow"), ((95, 96, 99), "आँधी-तूफ़ान", "Thunderstorm")]


def describe(code: int) -> tuple[str, str]:
    return next(((hi, en) for codes, hi, en in _CODES if code in codes), ("", ""))


class Weather:
    def __init__(self, http: httpx.AsyncClient):
        self._http = http

    async def at(self, lat: float, lng: float) -> dict | None:
        """{"now_c", "sky", "sky_en", "rain_chance"} for today there, or None when it can't be had."""
        try:
            r = await self._http.get(URL, timeout=5.0, params={
                "latitude": round(lat, 3), "longitude": round(lng, 3), "current": "temperature_2m,weather_code",
                "daily": "precipitation_probability_max", "forecast_days": 1, "timezone": "auto"})
            r.raise_for_status()
            data = r.json()
            sky, sky_en = describe(int(data["current"]["weather_code"]))
            rain = (data.get("daily", {}).get("precipitation_probability_max") or [None])[0]
            return {"now_c": round(data["current"]["temperature_2m"]), "sky": sky, "sky_en": sky_en,
                    "rain_chance": rain}
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            log.warning("weather unavailable: %s", e.__class__.__name__)
            return None
