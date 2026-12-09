"""Землетрясения USGS в радиусе от рудника."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable

from .. import net
from ..config import points_config
from ..models import Indicator
from ..utils import haversine_km, to_iso, utcnow

URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def fetch(days: int = 7) -> Iterable[Indicator]:
    cfg = points_config()
    center = next((p for p in cfg.get("points", []) if p["id"] == cfg.get("quake_center", "mine")), None)
    if center is None:
        return
    params = {
        "format": "geojson",
        "starttime": (utcnow() - timedelta(days=max(days, 1))).date().isoformat(),
        "latitude": center["lat"], "longitude": center["lon"],
        "maxradiuskm": cfg.get("quake_radius_km", 300),
        "minmagnitude": cfg.get("quake_min_magnitude", 2.5),
        "orderby": "time",
    }
    data = net.get(URL, params=params, timeout=30).json()
    for f in data.get("features", []):
        props, geom = f.get("properties", {}), f.get("geometry", {})
        lon, lat, depth = (geom.get("coordinates") or [None, None, None])[:3]
        if props.get("mag") is None or lat is None:
            continue
        ts = datetime.fromtimestamp(props["time"] / 1000, tz=timezone.utc)
        yield Indicator(
            series="quake", ts=to_iso(ts), value=float(props["mag"]), unit="magnitude", source="usgs",
            meta={
                "place": props.get("place"), "depth_km": depth, "usgs_id": f.get("id"),
                "distance_km": round(haversine_km(center["lat"], center["lon"], lat, lon), 1),
            },
        )
