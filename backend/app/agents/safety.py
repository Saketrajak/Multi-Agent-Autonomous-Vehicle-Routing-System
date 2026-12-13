"""Agent 3: Safety Coordinator Agent (TTC, Hallucination Veto, Groq Cross-Check)."""

from typing import Any

from app.agents.llm_clients import call_groq
from app.config import get_settings
from app.event_bus import get_event_bus
from app.observability.telemetry import get_telemetry
from app.security.audit import get_audit_logger
from app.security.guardrails import detect_trajectory_hallucination
from app.simulation.engine import SimulationEngine
from app.simulation.models import VehicleRole
from app.simulation.road_network import fetch_osrm_route


class SafetyCoordinatorAgent:
    """Verifies WGS84 trajectory validity, weather-scaled TTC, and holds veto authority."""

    name = "SafetyCoordinatorAgent"

    async def verify_and_apply(
        self,
        engine: SimulationEngine,
        perception: dict[str, Any],
        planner_output: dict[str, Any],
        cross_check_with_groq: bool = False,
    ) -> dict[str, Any]:
        settings = get_settings()
        telemetry = get_telemetry()
        audit = get_audit_logger()
        bus = get_event_bus()

        with telemetry.span("safety.verify", self.name):
            plans = planner_output["plans"]
            weather = perception["weather"]
            min_ttc_limit = settings.min_ttc_seconds * weather.get("braking_multiplier", 1.0)

            verdicts: dict[str, dict[str, Any]] = {}
            vetoed_any = False

            for vid, plan in plans.items():
                v = engine.vehicles.get(vid)
                if not v or v.status == "ARRIVED":
                    continue

                waypoints = [tuple(pt) for pt in plan["waypoints"]]
                valid_geom, geom_msg = detect_trajectory_hallucination(waypoints)

                if not valid_geom:
                    telemetry.hallucinations_caught += 1
                    telemetry.safety_vetoes += 1
                    vetoed_any = True
                    safe_path, _ = await fetch_osrm_route(v.lat, v.lng, v.goal_lat, v.goal_lng, engine.obstacles)
                    v.planned_path = safe_path
                    v.target_speed_kmh = 15.0
                    v.status = "EMERGENCY_STOP"
                    v.last_decision = f"VETOED & RECOVERED: {geom_msg}"
                    engine.emit_decision_popup(
                        title="Hallucination Veto & Safe Recovery",
                        what_it_did=f"Vetoed invalid waypoints on {vid}, capped speed to 15 km/h, and restored OSRM corridor.",
                        why_it_did=f"{geom_msg}. SafetyCoordinator overrode planner per SOP 3.",
                        vehicle_id=vid,
                        severity="critical",
                        apis_used=["SafetyGuard", "OSRM", "Groq", "RAG"],
                    )
                    await bus.publish("safety.veto", self.name, {"vehicle_id": vid, "reason": geom_msg})
                    audit.log(self.name, "trajectory_veto", "HALLUCINATION_BLOCKED", {"vehicle": vid, "reason": geom_msg})
                    verdicts[vid] = {"approved": False, "reason": geom_msg}
                    continue

                if v.ttc_s < min_ttc_limit and v.role != VehicleRole.EMERGENCY:
                    telemetry.safety_vetoes += 1
                    vetoed_any = True
                    v.target_speed_kmh = 0.0 if v.ttc_s < 1.2 else min(14.0, plan["proposed_speed_kmh"])
                    v.status = "BRAKING"
                    v.planned_path = waypoints
                    reason = f"TTC {v.ttc_s}s < {min_ttc_limit:.1f}s (wet/dry adjusted); braking"
                    v.last_decision = reason
                    engine.emit_decision_popup(
                        title="Safety Coordinator Braking Intervention",
                        what_it_did=f"{vid} decelerated to {v.target_speed_kmh:.0f} km/h (stop dist {v.stopping_distance_m}m).",
                        why_it_did=f"TTC dropped to {v.ttc_s}s (< {min_ttc_limit:.1f}s limit under {weather['condition']}, μ={weather['road_friction']}).",
                        vehicle_id=vid,
                        severity="warning",
                        apis_used=["SafetyGuard", "OpenWeather", "RAG"],
                    )
                    await bus.publish("safety.veto", self.name, {"vehicle_id": vid, "ttc_s": v.ttc_s})
                    audit.log(self.name, "ttc_intervention", "BRAKING_ENFORCED", {"vehicle": vid, "ttc_s": v.ttc_s})
                    verdicts[vid] = {"approved": False, "reason": reason}
                else:
                    v.planned_path = waypoints
                    v.target_speed_kmh = float(plan["proposed_speed_kmh"])
                    if v.target_speed_kmh == 0.0:
                        v.status = "BRAKING"
                    elif perception["emergency_nearby"].get(vid) and v.role != VehicleRole.EMERGENCY:
                        v.status = "YIELDING"
                    elif v.target_speed_kmh < 28.0:
                        v.status = "REROUTING"
                    else:
                        v.status = "CRUISING"
                    v.last_decision = plan["rationale"]
                    verdicts[vid] = {"approved": True, "reason": "Passed TTC & WGS84 kinematic checks"}

                telemetry.min_ttc_observed = min(telemetry.min_ttc_observed, v.ttc_s)

            groq_verdict = ""
            if cross_check_with_groq:
                groq_verdict, _ = await call_groq(
                    f"Weather: {weather['condition']} (mu={weather['road_friction']}). "
                    f"Verify safety verdicts: {verdicts}. Reply 'SAFE' or state risk in 1 concise sentence.",
                    system_instruction="You are an independent Safety Verifier LLM.",
                )

            return {"vetoed": vetoed_any, "verdicts": verdicts, "groq_cross_check": groq_verdict}
