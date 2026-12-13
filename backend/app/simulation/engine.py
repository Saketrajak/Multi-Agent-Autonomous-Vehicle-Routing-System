"""20Hz Real-World Geo-Spatial Autonomous Vehicle Physics & Scenario Engine."""

from datetime import datetime, timezone
import math
import uuid
from typing import Any

from app.simulation.models import (
    Obstacle,
    ScenarioType,
    VehicleRole,
    VehicleState,
    WeatherState,
)
from app.simulation.road_network import (
    bearing_deg,
    fetch_osrm_route,
    fetch_osrm_route_details,
    haversine_m,
    offset_latlng,
)


class SimulationEngine:
    """Manages real (lat, lng) multi-vehicle kinematics, OSRM routes, weather braking & TTC."""

    def __init__(self) -> None:
        self.center_lat: float = 12.9756  # MG Road, Bengaluru
        self.center_lng: float = 77.6066
        self.location_name: str = "MG Road, Bengaluru"
        self.scenario: ScenarioType = ScenarioType.CITY_INTERSECTION
        self.running: bool = False
        self.tick_count: int = 0
        self.weather: WeatherState = WeatherState()
        self.vehicles: dict[str, VehicleState] = {}
        self.obstacles: list[Obstacle] = []
        self.route_info: dict[str, Any] = {
            "start_name": "MG Road Metro",
            "end_name": "Trinity Circle",
            "start_lat": 12.9756,
            "start_lng": 77.6010,
            "end_lat": 12.9732,
            "end_lng": 77.6170,
            "distance_km": 1.8,
            "duration_min": 4.2,
            "roads": ["MG Road"],
        }
        self.latest_decision_popup: dict[str, Any] | None = None
        self._popup_seq: int = 0
        self._load_sync_defaults(self.scenario)

    def emit_decision_popup(
        self,
        title: str,
        what_it_did: str,
        why_it_did: str,
        vehicle_id: str = "AV-01",
        severity: str = "info",
        apis_used: list[str] | None = None,
    ) -> dict[str, Any]:
        self._popup_seq += 1
        self.latest_decision_popup = {
            "id": self._popup_seq,
            "title": title,
            "what_it_did": what_it_did,
            "why_it_did": why_it_did,
            "vehicle_id": vehicle_id,
            "severity": severity,
            "apis_used": apis_used or ["OSRM", "OpenWeather", "RAG", "MCP"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        return self.latest_decision_popup

    def _compute_stopping_distance_m(self, speed_kmh: float) -> float:
        """Physics: d = v*t_react + v^2 / (2 * mu * g)."""
        v_ms = speed_kmh / 3.6
        t_react = 0.65
        mu = max(self.weather.road_friction, 0.25)
        g = 9.81
        d = v_ms * t_react + (v_ms ** 2) / (2.0 * mu * g)
        return round(max(4.0, d), 1)

    def _load_sync_defaults(self, scenario: ScenarioType) -> None:
        self.scenario = scenario
        self.tick_count = 0
        self.vehicles.clear()
        self.obstacles.clear()
        c_lat, c_lng = self.center_lat, self.center_lng

        if scenario == ScenarioType.CITY_INTERSECTION:
            s1, g1 = offset_latlng(c_lat, c_lng, -120, -450), offset_latlng(c_lat, c_lng, 120, 480)
            s2, g2 = offset_latlng(c_lat, c_lng, 360, 40), offset_latlng(c_lat, c_lng, -340, -20)
            obs_pt = offset_latlng(c_lat, c_lng, 10, 60)

            self.vehicles["AV-01"] = VehicleState(
                id="AV-01", name="Ego-Alpha", role=VehicleRole.EGO_AV,
                lat=s1[0], lng=s1[1], heading_deg=75.0, speed_kmh=38.0, target_speed_kmh=42.0,
                goal_lat=g1[0], goal_lng=g1[1], color="#0EA5E9",
            )
            self.vehicles["AV-02"] = VehicleState(
                id="AV-02", name="Coop-Beta", role=VehicleRole.COOPERATIVE_AV,
                lat=s2[0], lng=s2[1], heading_deg=185.0, speed_kmh=34.0, target_speed_kmh=38.0,
                goal_lat=g2[0], goal_lng=g2[1], color="#8B5CF6",
            )
            self.obstacles.append(Obstacle(id="OBS-1", kind="roadwork", lat=obs_pt[0], lng=obs_pt[1], radius_m=18.0))

        elif scenario == ScenarioType.HIGHWAY_MERGE:
            s1, g1 = offset_latlng(c_lat, c_lng, -240, -520), offset_latlng(c_lat, c_lng, 160, 560)
            s2, g2 = offset_latlng(c_lat, c_lng, -40, -560), offset_latlng(c_lat, c_lng, 160, 560)
            self.vehicles["AV-01"] = VehicleState(
                id="AV-01", name="Ego-Merger", role=VehicleRole.EGO_AV,
                lat=s1[0], lng=s1[1], heading_deg=60.0, speed_kmh=48.0, target_speed_kmh=62.0,
                goal_lat=g1[0], goal_lng=g1[1], color="#0EA5E9",
            )
            self.vehicles["AV-02"] = VehicleState(
                id="AV-02", name="Express-Cruiser", role=VehicleRole.COOPERATIVE_AV,
                lat=s2[0], lng=s2[1], heading_deg=80.0, speed_kmh=64.0, target_speed_kmh=68.0,
                goal_lat=g2[0], goal_lng=g2[1], color="#8B5CF6",
            )

        elif scenario == ScenarioType.EMERGENCY_YIELD:
            s1, g1 = offset_latlng(c_lat, c_lng, -20, -260), offset_latlng(c_lat, c_lng, 80, 520)
            s_amb, g_amb = offset_latlng(c_lat, c_lng, -60, -520), offset_latlng(c_lat, c_lng, 80, 540)
            self.vehicles["AV-01"] = VehicleState(
                id="AV-01", name="Ego-Alpha", role=VehicleRole.EGO_AV,
                lat=s1[0], lng=s1[1], heading_deg=82.0, speed_kmh=40.0, target_speed_kmh=45.0,
                goal_lat=g1[0], goal_lng=g1[1], color="#0EA5E9",
            )
            self.vehicles["AMB-108"] = VehicleState(
                id="AMB-108", name="Ambulance-108", role=VehicleRole.EMERGENCY,
                lat=s_amb[0], lng=s_amb[1], heading_deg=82.0, speed_kmh=68.0, target_speed_kmh=72.0,
                goal_lat=g_amb[0], goal_lng=g_amb[1], color="#EF4444",
            )

        elif scenario == ScenarioType.PEDESTRIAN_CROSSWALK:
            s1, g1 = offset_latlng(c_lat, c_lng, -30, -450), offset_latlng(c_lat, c_lng, 60, 480)
            ped_pt = offset_latlng(c_lat, c_lng, -35, 10)
            self.vehicles["AV-01"] = VehicleState(
                id="AV-01", name="Ego-Alpha", role=VehicleRole.EGO_AV,
                lat=s1[0], lng=s1[1], heading_deg=82.0, speed_kmh=38.0, target_speed_kmh=42.0,
                goal_lat=g1[0], goal_lng=g1[1], color="#0EA5E9",
            )
            self.obstacles.append(
                Obstacle(id="PED-1", kind="pedestrian", lat=ped_pt[0], lng=ped_pt[1], radius_m=8.0, v_lat=0.00004, v_lng=0.0)
            )

        for v in self.vehicles.values():
            v.planned_path = [(v.lat, v.lng), (v.goal_lat, v.goal_lng)]
            v.stopping_distance_m = self._compute_stopping_distance_m(v.speed_kmh)

    async def load_scenario_async(self, scenario: ScenarioType, center_lat: float | None = None, center_lng: float | None = None, location_name: str | None = None) -> None:
        if center_lat is not None and center_lng is not None:
            self.center_lat = center_lat
            self.center_lng = center_lng
        if location_name:
            self.location_name = location_name
        self._load_sync_defaults(scenario)
        for v in self.vehicles.values():
            details = await fetch_osrm_route_details(v.lat, v.lng, v.goal_lat, v.goal_lng, self.obstacles)
            v.planned_path = details["waypoints"]
            v.route_source = details["source"]
            if v.role == VehicleRole.EGO_AV:
                self.route_info = {
                    "start_name": f"{self.location_name} (Start A)",
                    "end_name": f"{self.location_name} (Dest B)",
                    "start_lat": v.lat,
                    "start_lng": v.lng,
                    "end_lat": v.goal_lat,
                    "end_lng": v.goal_lng,
                    "distance_km": details["distance_km"],
                    "duration_min": details["duration_min"],
                    "roads": details["roads"],
                }

    async def set_custom_route(
        self,
        start_name: str,
        start_lat: float,
        start_lng: float,
        end_name: str,
        end_lat: float,
        end_lng: float,
    ) -> dict[str, Any]:
        """Configure a real-world Origin A -> Destination B route and place fleet/hazards along it."""
        self.center_lat = round((start_lat + end_lat) / 2.0, 6)
        self.center_lng = round((start_lng + end_lng) / 2.0, 6)
        self.location_name = f"{start_name.split(',')[0]} → {end_name.split(',')[0]}"
        self.tick_count = 0
        self.vehicles.clear()
        self.obstacles.clear()

        details = await fetch_osrm_route_details(start_lat, start_lng, end_lat, end_lng, None)
        waypoints = details["waypoints"]
        mid_idx = max(1, len(waypoints) // 2)
        mid_pt = waypoints[mid_idx] if waypoints else (self.center_lat, self.center_lng)

        # Spawn Ego AV at Start A driving to Destination B
        self.vehicles["AV-01"] = VehicleState(
            id="AV-01", name="Ego-Alpha", role=VehicleRole.EGO_AV,
            lat=start_lat, lng=start_lng, heading_deg=bearing_deg(start_lat, start_lng, end_lat, end_lng),
            speed_kmh=40.0, target_speed_kmh=46.0, goal_lat=end_lat, goal_lng=end_lng,
            color="#0EA5E9", planned_path=waypoints, route_source=details["source"],
        )

        # Spawn Cooperative AV approaching midpoint from perpendicular offset
        coop_start = offset_latlng(mid_pt[0], mid_pt[1], 220, 120)
        coop_goal = offset_latlng(mid_pt[0], mid_pt[1], -220, -120)
        coop_path, coop_src = await fetch_osrm_route(coop_start[0], coop_start[1], coop_goal[0], coop_goal[1])
        self.vehicles["AV-02"] = VehicleState(
            id="AV-02", name="Coop-Beta", role=VehicleRole.COOPERATIVE_AV,
            lat=coop_start[0], lng=coop_start[1], heading_deg=bearing_deg(coop_start[0], coop_start[1], coop_goal[0], coop_goal[1]),
            speed_kmh=34.0, target_speed_kmh=38.0, goal_lat=coop_goal[0], goal_lng=coop_goal[1],
            color="#8B5CF6", planned_path=coop_path, route_source=coop_src,
        )

        # Place a roadwork hazard near 60% of the route so AI rerouting is clearly demonstrated
        haz_idx = min(len(waypoints) - 1, max(1, int(len(waypoints) * 0.6)))
        haz_pt = waypoints[haz_idx] if waypoints else mid_pt
        self.obstacles.append(Obstacle(id="OBS-1", kind="roadwork", lat=haz_pt[0], lng=haz_pt[1], radius_m=18.0))

        # Recompute Ego route around the obstacle
        avoid_details = await fetch_osrm_route_details(start_lat, start_lng, end_lat, end_lng, self.obstacles)
        self.vehicles["AV-01"].planned_path = avoid_details["waypoints"]

        self.route_info = {
            "start_name": start_name,
            "end_name": end_name,
            "start_lat": start_lat,
            "start_lng": start_lng,
            "end_lat": end_lat,
            "end_lng": end_lng,
            "distance_km": avoid_details["distance_km"],
            "duration_min": avoid_details["duration_min"],
            "roads": avoid_details["roads"],
        }
        self.emit_decision_popup(
            title="Route Planned (A → B)",
            what_it_did=f"Dispatched AV-01 on {avoid_details['distance_km']} km street route ({avoid_details['duration_min']} min ETA) with hazard detour.",
            why_it_did=f"Fused OSRM street geometry + OpenWeather ({self.weather.condition}, μ={self.weather.road_friction}, {self.weather.braking_multiplier}× braking) + RAG rules.",
            vehicle_id="AV-01",
            severity="info",
            apis_used=["OSRM", "Nominatim", "OpenWeather", "RAG", "MCP"],
        )
        return self.route_info

    def load_scenario(self, scenario: ScenarioType) -> None:
        self._load_sync_defaults(scenario)

    def inject_hazard(self, kind: str, lat: float, lng: float) -> Obstacle:
        obs = Obstacle(
            id=f"HAZ-{uuid.uuid4().hex[:5].upper()}",
            kind=kind,
            lat=round(lat, 6),
            lng=round(lng, 6),
            radius_m=8.0 if kind == "pedestrian" else 16.0,
            v_lat=0.00003 if kind == "pedestrian" else 0.0,
            v_lng=0.0,
        )
        self.obstacles.append(obs)
        return obs

    def set_weather(
        self,
        condition: str,
        visibility_m: float,
        rain_mm: float,
        temp_c: float = 26.0,
        city: str | None = None,
        source: str = "openweather",
    ) -> None:
        friction = 0.85
        if rain_mm > 0.5 or "rain" in condition.lower() or "drizzle" in condition.lower():
            friction = 0.55
        elif "fog" in condition.lower() or "mist" in condition.lower() or visibility_m < 1500:
            friction = 0.68
        multiplier = round(0.85 / friction, 2)
        self.weather = WeatherState(
            city=city or self.weather.city,
            condition=condition,
            temp_c=temp_c,
            visibility_m=visibility_m,
            road_friction=friction,
            rain_mm=rain_mm,
            braking_multiplier=multiplier,
            source=source,
        )

    def set_sensor_degraded(self, degraded: bool) -> None:
        for v in self.vehicles.values():
            v.sensor_degraded = degraded
            v.sensor_range_m = 55.0 if degraded else 140.0
            if degraded:
                v.target_speed_kmh = min(v.target_speed_kmh, 20.0)
                v.last_decision = "FAIL-SAFE: Sensor degraded, capping speed to 20 km/h"

    def step(self, dt: float = 0.05) -> None:
        """Advance 2D WGS84 geo-kinematics by dt seconds."""
        if not self.running:
            return
        self.tick_count += 1

        # Move dynamic obstacles (pedestrians oscillating across crosswalk)
        for obs in self.obstacles:
            if obs.v_lat != 0.0 or obs.v_lng != 0.0:
                obs.lat += obs.v_lat * dt
                obs.lng += obs.v_lng * dt
                if abs(obs.lat - self.center_lat) > 0.001:
                    obs.v_lat *= -1.0

        for v in self.vehicles.values():
            dist_goal_m = haversine_m(v.lat, v.lng, v.goal_lat, v.goal_lng)
            if dist_goal_m < 15.0:
                v.speed_kmh = 0.0
                v.stopping_distance_m = 0.0
                v.status = "ARRIVED"
                continue

            # Friction-limited acceleration / braking
            accel_rate = 26.0 * self.weather.road_friction
            if v.speed_kmh < v.target_speed_kmh:
                v.speed_kmh = min(v.target_speed_kmh, v.speed_kmh + accel_rate * dt)
            elif v.speed_kmh > v.target_speed_kmh:
                v.speed_kmh = max(v.target_speed_kmh, v.speed_kmh - (accel_rate * 2.0) * dt)

            v.stopping_distance_m = self._compute_stopping_distance_m(v.speed_kmh)

            # Advance along planned_path waypoints
            target_wp = (v.goal_lat, v.goal_lng)
            if v.planned_path:
                while len(v.planned_path) > 1 and haversine_m(v.lat, v.lng, v.planned_path[0][0], v.planned_path[0][1]) < 12.0:
                    v.planned_path.pop(0)
                target_wp = v.planned_path[0]

            seg_dist_m = haversine_m(v.lat, v.lng, target_wp[0], target_wp[1])
            if seg_dist_m > 0.5:
                v.heading_deg = round(bearing_deg(v.lat, v.lng, target_wp[0], target_wp[1]), 1)
                # 1.8x visual speed scale so city driving looks crisp in demo
                step_m = min(seg_dist_m, (v.speed_kmh / 3.6) * 1.8 * dt)
                ratio = step_m / seg_dist_m
                v.lat = round(v.lat + (target_wp[0] - v.lat) * ratio, 6)
                v.lng = round(v.lng + (target_wp[1] - v.lng) * ratio, 6)

            v.ttc_s = self._compute_min_ttc(v)

    def _compute_min_ttc(self, vehicle: VehicleState) -> float:
        speed_ms = max(vehicle.speed_kmh / 3.6, 0.2)
        min_ttc = 99.0

        for obs in self.obstacles:
            d_m = haversine_m(vehicle.lat, vehicle.lng, obs.lat, obs.lng) - obs.radius_m - 3.0
            if d_m <= 0:
                return 0.1
            brg = bearing_deg(vehicle.lat, vehicle.lng, obs.lat, obs.lng)
            diff = abs((brg - vehicle.heading_deg + 180) % 360 - 180)
            if diff < 60.0:
                min_ttc = min(min_ttc, d_m / speed_ms)

        for other in self.vehicles.values():
            if other.id == vehicle.id:
                continue
            d_m = haversine_m(vehicle.lat, vehicle.lng, other.lat, other.lng) - 6.0
            if d_m <= 0:
                return 0.1
            min_ttc = min(min_ttc, d_m / speed_ms)

        return round(min_ttc, 2)

    def snapshot(self) -> dict[str, Any]:
        return {
            "center": {"lat": self.center_lat, "lng": self.center_lng, "name": self.location_name},
            "route_info": self.route_info,
            "latest_decision_popup": self.latest_decision_popup,
            "scenario": self.scenario.value,
            "running": self.running,
            "tick": self.tick_count,
            "weather": self.weather.to_dict(),
            "vehicles": [v.to_dict() for v in self.vehicles.values()],
            "obstacles": [o.to_dict() for o in self.obstacles],
        }


_sim_engine = SimulationEngine()


def get_simulation_engine() -> SimulationEngine:
    return _sim_engine
