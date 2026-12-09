"""Погода Open-Meteo по точкам (рудник, ЗИФ, село, перевалы): прошлые дни + прогноз на 3 дня."""
from __future__ import annotations

from datetime import date
from typing import Iterable

from .. import net
from ..config import points_config
from ..models import Indicator

URL = "https://api.open-meteo.com/v1/forecast"
DAILY = [
    "temperature_2m_min",
    "temperature_2m_max",
    "snowfall_sum",
    "precipitation_sum",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
]


def fetch(days: int = 7) -> Iterable[Indicator]:
    today = date.today().isoformat()
    for p in points_config().get("points", []):
        params = {
            "latitude": p["lat"], "longitude": p["lon"], "daily": ",".join(DAILY),
            "past_days": max(0, min(days, 92)), "forecast_days": 3, "timezone": "Asia/Bishkek",
        }
        if p.get("elevation") is not None:
            params["elevation"] = p["elevation"]
        data = net.get(URL, params=params).json()
        daily, units = data.get("daily", {}), data.get("daily_units", {})
        for i, day in enumerate(daily.get("time", [])):
            for var in DAILY:
                v = (daily.get(var) or [None] * (i + 1))[i]
                if v is None:
                    continue
                yield Indicator(
                    series=f"weather.{p['id']}.{var}", ts=day, value=float(v), unit=units.get(var, ""),
                    source="open-meteo", meta={"forecast": day > today, "point": p["name"]},
                )
