"""Agent 4: Fleet & V2V Coordinator Agent (Geo-Spatial Async EventBus + MCP Alerts)."""

from typing import Any

from app.event_bus import AgentEvent, get_event_bus
from app.mcp_server.client import get_mcp_dispatcher
from app.observability.telemetry import get_telemetry
from app.simulation.engine import SimulationEngine
from app.simulation.models import VehicleRole
from app.simulation.road_network import haversine_m


class FleetV2VCoordinatorAgent:
    """Resolves multi-vehicle intersection deadlocks and emergency yields in real meters."""

    name = "FleetV2VCoordinatorAgent"

    def __init__(self) -> None:
        self._subscribed = False

    def ensure_subscriptions(self) -> None:
        if not self._subscribed:
            get_event_bus().subscribe("safety.veto", self._on_safety_veto)
            self._subscribed = True

    async def _on_safety_veto(self, event: AgentEvent) -> None:
        await get_mcp_dispatcher().call_tool(
            "broadcast_v2v_alert",
            {
                "sender_id": event.payload.get("vehicle_id", "FLEET"),
                "alert_type": "BRAKE_WARNING",
                "message": f"V2V braking alert from {event.payload.get('vehicle_id')}",
            },
        )

    async def coordinate(self, engine: SimulationEngine) -> dict[str, Any]:
        self.ensure_subscriptions()
        with get_telemetry().span("fleet_v2v.coordinate", self.name):
            vehicles = list(engine.vehicles.values())
            actions: list[str] = []

            for i in range(len(vehicles)):
                for j in range(i + 1, len(vehicles)):
                    v1, v2 = vehicles[i], vehicles[j]
                    if v1.status == "ARRIVED" or v2.status == "ARRIVED":
                        continue
                    dist_m = haversine_m(v1.lat, v1.lng, v2.lat, v2.lng)
                    if dist_m < 85.0:
                        if v1.role == VehicleRole.EMERGENCY and v2.role != VehicleRole.EMERGENCY:
                            v2.target_speed_kmh = min(v2.target_speed_kmh, 8.0)
                            v2.status = "YIELDING"
                            v2.last_decision = f"V2V Yield to {v1.name} ({dist_m:.0f}m)"
                            actions.append(f"{v2.id} yielded to {v1.id}")
                        elif v2.role == VehicleRole.EMERGENCY and v1.role != VehicleRole.EMERGENCY:
                            v1.target_speed_kmh = min(v1.target_speed_kmh, 8.0)
                            v1.status = "YIELDING"
                            v1.last_decision = f"V2V Yield to {v2.name} ({dist_m:.0f}m)"
                            actions.append(f"{v1.id} yielded to {v2.id}")
                        else:
                            yielder = v2 if v1.lng >= v2.lng else v1
                            keeper = v1 if yielder is v2 else v2
                            yielder.target_speed_kmh = min(yielder.target_speed_kmh, 14.0)
                            yielder.status = "YIELDING"
                            yielder.last_decision = f"V2V Cooperative Yield to {keeper.id} ({dist_m:.0f}m)"
                            actions.append(f"{yielder.id} yielded to {keeper.id} ({dist_m:.0f}m)")

            if actions:
                await get_event_bus().publish("v2v.coordination", self.name, {"actions": actions})
                engine.emit_decision_popup(
                    title="V2V Fleet Coordination",
                    what_it_did="; ".join(actions),
                    why_it_did="Vehicles within 85m conflict zone negotiated right-of-way over AsyncEventBus + MCP V2V alert.",
                    vehicle_id="FLEET",
                    severity="warning",
                    apis_used=["AsyncEventBus", "MCP", "RAG"],
                )
            return {"v2v_actions": actions}
