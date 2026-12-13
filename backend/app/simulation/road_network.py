"""Real-world Geo-Routing via OSRM + OpenStreetMap Nominatim/Overpass with offline fallback."""

import math
from typing import Any

import httpx

from app.simulation.models import Obstacle


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return great-circle distance in meters between two WGS84 points."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return compass bearing in degrees (0=North, 90=East)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def offset_latlng(lat: float, lng: float, north_m: float, east_m: float) -> tuple[float, float]:
    """Offset a WGS84 point by north_m and east_m meters."""
    d_lat = north_m / 111320.0
    d_lng = east_m / (111320.0 * max(math.cos(math.radians(lat)), 0.1))
    return (round(lat + d_lat, 6), round(lng + d_lng, 6))


_GEOCODE_CACHE: dict[str, dict[str, Any]] = {}


async def geocode_city(query: str) -> dict[str, Any]:
    """Resolve a place name to (lat, lng) via Nominatim with progressive query simplification."""
    cache_key = query.strip().lower()
    if cache_key in _GEOCODE_CACHE:
        return _GEOCODE_CACHE[cache_key]

    # Try full query first, then comma-split prefix, then last 2 words
    candidates = [query.strip()]
    if "," in query:
        parts = [p.strip() for p in query.split(",") if p.strip()]
        if parts:
            candidates.append(parts[0])
            if len(parts) >= 2:
                candidates.append(f"{parts[0]}, {parts[-1]}")
    words = query.strip().split()
    if len(words) > 2:
        candidates.append(" ".join(words[:2]))
        candidates.append(" ".join(words[-2:]))

    try:
        async with httpx.AsyncClient(timeout=5.0, headers={"User-Agent": "SIH26037-MobilityAgent/1.0"}) as client:
            for cand in dict.fromkeys(candidates):
                resp = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": cand, "format": "json", "limit": 1},
                )
                resp.raise_for_status()
                items = resp.json()
                if items:
                    res = {
                        "status": "ok",
                        "name": items[0].get("display_name", cand),
                        "lat": float(items[0]["lat"]),
                        "lng": float(items[0]["lon"]),
                    }
                    _GEOCODE_CACHE[cache_key] = res
                    return res
    except Exception:
        pass
    return {"status": "fallback", "name": "MG Road, Bengaluru, India", "lat": 12.9756, "lng": 77.6066}


async def fetch_osrm_route_details(
    start_lat: float,
    start_lng: float,
    goal_lat: float,
    goal_lng: float,
    obstacles: list[Obstacle] | None = None,
) -> dict[str, Any]:
    """Fetch street-following OSRM route with distance_km, duration_min, and road names."""
    url = (
        f"https://router.project-osrm.org/route/v1/driving/"
        f"{start_lng},{start_lat};{goal_lng},{goal_lat}"
    )
    waypoints: list[tuple[float, float]] = []
    source = "osrm_live"
    distance_km = round(haversine_m(start_lat, start_lng, goal_lat, goal_lng) / 1000.0, 2)
    duration_min = round((distance_km / 35.0) * 60.0, 1)
    roads: list[str] = []

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, params={"overview": "full", "geometries": "geojson", "steps": "true"})
            resp.raise_for_status()
            data = resp.json()
            routes = data.get("routes", [])
            if routes:
                r0 = routes[0]
                coords = r0["geometry"]["coordinates"]
                waypoints = [(round(c[1], 6), round(c[0], 6)) for c in coords]
                distance_km = round(r0.get("distance", distance_km * 1000.0) / 1000.0, 2)
                duration_min = round(r0.get("duration", duration_min * 60.0) / 60.0, 1)
                for leg in r0.get("legs", []):
                    for step in leg.get("steps", []):
                        name = step.get("name")
                        if name and name not in roads:
                            roads.append(name)
    except Exception:
        source = "geo_fallback"

    if not waypoints:
        steps = 12
        waypoints = [
            (
                round(start_lat + (goal_lat - start_lat) * (i / steps), 6),
                round(start_lng + (goal_lng - start_lng) * (i / steps), 6),
            )
            for i in range(steps + 1)
        ]

    if obstacles:
        adjusted: list[tuple[float, float]] = []
        for lat, lng in waypoints:
            nudge_lat, nudge_lng = lat, lng
            for obs in obstacles:
                d = haversine_m(lat, lng, obs.lat, obs.lng)
                clearance = obs.radius_m + 14.0
                if 0.1 < d < clearance:
                    push = (clearance - d) + 6.0
                    d_lat = lat - obs.lat
                    d_lng = lng - obs.lng
                    norm = math.hypot(d_lat, d_lng) or 1e-5
                    nudge_lat = round(lat + (d_lat / norm) * (push / 111320.0), 6)
                    nudge_lng = round(lng + (d_lng / norm) * (push / 111320.0), 6)
            adjusted.append((nudge_lat, nudge_lng))
        waypoints = adjusted

    return {
        "waypoints": waypoints,
        "source": source,
        "distance_km": distance_km,
        "duration_min": duration_min,
        "roads": roads[:6],
    }


async def fetch_osrm_route(
    start_lat: float,
    start_lng: float,
    goal_lat: float,
    goal_lng: float,
    obstacles: list[Obstacle] | None = None,
) -> tuple[list[tuple[float, float]], str]:
    """Convenience wrapper returning (waypoints, source)."""
    details = await fetch_osrm_route_details(start_lat, start_lng, goal_lat, goal_lng, obstacles)
    return details["waypoints"], details["source"]


async def fetch_osm_road_summary(lat: float = 12.9756, lng: float = 77.6066) -> dict[str, Any]:
    """Fetch nearby OpenStreetMap road metadata via Overpass API."""
    query = f'[out:json][timeout:6];way(around:300,{lat},{lng})["highway"];out body 8;'
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post("https://overpass-api.de/api/interpreter", data={"data": query})
            resp.raise_for_status()
            elements = resp.json().get("elements", [])
            roads = [
                {
                    "id": el.get("id"),
                    "name": el.get("tags", {}).get("name", "Unnamed Road"),
                    "highway": el.get("tags", {}).get("highway", "road"),
                    "maxspeed": el.get("tags", {}).get("maxspeed", "50"),
                }
                for el in elements
            ]
            return {"status": "ok", "lat": lat, "lng": lng, "roads": roads}
    except Exception as exc:
        return {"status": "fallback", "error": str(exc), "roads": []}
