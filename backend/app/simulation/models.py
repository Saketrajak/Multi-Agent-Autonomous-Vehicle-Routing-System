"""Geo-spatial simulation domain models using real WGS84 (lat, lng) coordinates."""

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ScenarioType(str, Enum):
    CITY_INTERSECTION = "city_intersection"
    HIGHWAY_MERGE = "highway_merge"
    EMERGENCY_YIELD = "emergency_yield"
    PEDESTRIAN_CROSSWALK = "pedestrian_crosswalk"


class VehicleRole(str, Enum):
    EGO_AV = "ego_av"
    COOPERATIVE_AV = "cooperative_av"
    EMERGENCY = "emergency"
    TRAFFIC = "traffic"


@dataclass
class WeatherState:
    city: str = "Bengaluru,IN"
    condition: str = "Clear"
    temp_c: float = 26.0
    visibility_m: float = 10000.0
    road_friction: float = 0.85
    rain_mm: float = 0.0
    braking_multiplier: float = 1.0
    source: str = "synthetic"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Obstacle:
    id: str
    kind: str  # "static_barrier", "pedestrian", "roadwork", "stalled_car"
    lat: float
    lng: float
    radius_m: float = 12.0
    v_lat: float = 0.0
    v_lng: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VehicleState:
    id: str
    name: str
    role: VehicleRole
    lat: float
    lng: float
    heading_deg: float  # 0 = North, 90 = East, 180 = South, 270 = West
    speed_kmh: float
    target_speed_kmh: float
    goal_lat: float
    goal_lng: float
    color: str = "#0EA5E9"
    status: str = "CRUISING"
    ttc_s: float = 99.0
    stopping_distance_m: float = 12.0
    sensor_range_m: float = 140.0
    sensor_degraded: bool = False
    planned_path: list[tuple[float, float]] = field(default_factory=list)  # [(lat, lng), ...]
    last_decision: str = "Nominal cruise"
    route_source: str = "osrm"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["role"] = self.role.value
        return d
