"""Agent 1: Environment Perception Agent (Geo-Sensors + Live OpenWeatherMap)."""

from typing import Any

from app.agents.llm_clients import fetch_live_weather
from app.event_bus import get_event_bus
from app.observability.telemetry import get_telemetry
from app.simulation.engine import SimulationEngine
from app.simulation.models import VehicleRole
from app.simulation.road_network import haversine_m


class EnvironmentPerceptionAgent:
    """Fuses WGS84 sensor cones, obstacles, emergency beacons, and live OpenWeatherMap data."""

    name = "EnvironmentPerceptionAgent"

    async def sync_live_weather(self, engine: SimulationEngine, city: str | None = None) -> dict[str, Any]:
        with get_telemetry().span("perception.fetch_weather", self.name, city=city or "default"):
            weather = await fetch_live_weather(city)
            engine.set_weather(
                condition=weather["condition"],
                visibility_m=weather["visibility_m"],
                rain_mm=weather["rain_mm"],
                temp_c=weather.get("temp_c", 26.0),
                city=weather.get("city", engine.weather.city),
                source=weather["source"],
            )
            return engine.weather.to_dict()

    async def perceive(self, engine: SimulationEngine) -> dict[str, Any]:
        with get_telemetry().span("perception.scan", self.name, vehicles=len(engine.vehicles)):
            hazards_by_vehicle: dict[str, list[dict[str, Any]]] = {}
            emergency_nearby: dict[str, bool] = {}

            for vid, v in engine.vehicles.items():
                detected: list[dict[str, Any]] = []
                for obs in engine.obstacles:
                    dist_m = haversine_m(v.lat, v.lng, obs.lat, obs.lng)
                    if dist_m <= v.sensor_range_m:
                        detected.append(
                            {
                                "id": obs.id,
                                "kind": obs.kind,
                                "distance_m": round(dist_m, 1),
                                "lat": obs.lat,
                                "lng": obs.lng,
                            }
                        )
                hazards_by_vehicle[vid] = detected

                has_emergency = any(
                    other.role == VehicleRole.EMERGENCY
                    and other.id != vid
                    and haversine_m(other.lat, other.lng, v.lat, v.lng) <= 130.0
                    for other in engine.vehicles.values()
                )
                emergency_nearby[vid] = has_emergency

            snapshot = {
                "weather": engine.weather.to_dict(),
                "hazards_by_vehicle": hazards_by_vehicle,
                "emergency_nearby": emergency_nearby,
                "obstacle_count": len(engine.obstacles),
                "sensor_degraded": any(v.sensor_degraded for v in engine.vehicles.values()),
            }

            await get_event_bus().publish(
                "perception.update",
                self.name,
                {"obstacle_count": len(engine.obstacles), "weather": engine.weather.condition},
            )
            return snapshot
