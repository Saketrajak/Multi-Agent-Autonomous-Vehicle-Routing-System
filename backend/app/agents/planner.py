"""Agent 2: Path Planner Agent (Real MCP Client + OSRM + Hybrid RAG + Gemini + SK)."""

import time
from typing import Any

from app.agents.llm_clients import call_gemini_with_groq_failover
from app.agents.syllabus_adapters import invoke_semantic_kernel_status
from app.mcp_server.client import get_mcp_dispatcher
from app.observability.telemetry import get_telemetry
from app.rag.retriever import get_rag_retriever
from app.simulation.engine import SimulationEngine
from app.simulation.models import VehicleRole


class PathPlannerAgent:
    """Computes collision-free geo-routes via MCP tools, Hybrid RAG, Semantic Kernel, and Gemini."""

    name = "PathPlannerAgent"

    def __init__(self) -> None:
        self._last_osrm_reroute: dict[str, tuple[float, tuple[str, ...]]] = {}

    async def plan(
        self,
        engine: SimulationEngine,
        perception: dict[str, Any],
        use_llm_reasoning: bool = False,
        inject_hallucination: bool = False,
        trigger_reason: str = "periodic",
    ) -> dict[str, Any]:
        with get_telemetry().span("planner.compute_paths", self.name, trigger=trigger_reason):
            rag = get_rag_retriever()
            mcp_client = get_mcp_dispatcher()
            weather = perception["weather"]
            plans: dict[str, dict[str, Any]] = {}

            # Weather-adjusted speed ceiling from RAG SOP 1
            max_allowed = 80.0
            if weather["road_friction"] < 0.65:
                max_allowed = 48.0
            elif weather["visibility_m"] < 1500:
                max_allowed = 38.0

            for vid, v in engine.vehicles.items():
                # Only recompute OSRM via MCP if path is empty or a new hazard entered sensor range (4s cooldown)
                nearby = perception["hazards_by_vehicle"].get(vid, [])
                obs_sig = tuple(sorted(h["id"] for h in nearby))
                now = time.monotonic()
                last_t, last_sig = self._last_osrm_reroute.get(vid, (0.0, ()))
                need_reroute = len(v.planned_path) <= 2 or (nearby and (obs_sig != last_sig or now - last_t > 4.0))
                if need_reroute:
                    self._last_osrm_reroute[vid] = (now, obs_sig)
                    mcp_res = await mcp_client.call_tool("compute_osrm_path", {"vehicle_id": vid})
                    waypoints = mcp_res.get("waypoints", v.planned_path or [(v.lat, v.lng), (v.goal_lat, v.goal_lng)])
                else:
                    waypoints = v.planned_path

                emerg = perception["emergency_nearby"].get(vid, False)
                proposed_speed = min(max_allowed, 72.0 if v.role == VehicleRole.EMERGENCY else 46.0)
                rationale = f"OSRM corridor ({weather['condition']}, mu={weather['road_friction']})"

                if v.sensor_degraded:
                    proposed_speed = min(proposed_speed, 20.0)
                    rationale = "Sensor degraded fail-safe: speed capped at 20 km/h (SOP 2)"
                elif emerg and v.role != VehicleRole.EMERGENCY:
                    proposed_speed = 10.0
                    rationale = "Yielding corridor to approaching Ambulance (MVA 194E)"
                elif any(h["kind"] == "pedestrian" and h["distance_m"] < 65.0 for h in nearby):
                    proposed_speed = 0.0
                    rationale = "Pedestrian in crosswalk zone -> full stop (IRC:103-2012)"
                elif nearby:
                    closest = min(nearby, key=lambda h: h["distance_m"])
                    if closest["distance_m"] < max(45.0, v.stopping_distance_m * 1.6):
                        proposed_speed = 22.0
                        rationale = f"Rerouting around {closest['kind']} at {closest['distance_m']}m"

                # Test failure recovery: simulate an LLM spatial hallucination
                if inject_hallucination and v.role == VehicleRole.EGO_AV:
                    waypoints = [(v.lat, v.lng), (999.0, 999.0)]
                    rationale = "SIMULATED HALLUCINATION: Out-of-bounds WGS84 jump"

                rag_res = await mcp_client.call_tool("query_traffic_regulations", {"topic": rationale})
                citations = [c["doc_id"] for c in rag_res.get("citations", [])]

                plans[vid] = {
                    "waypoints": waypoints,
                    "proposed_speed_kmh": proposed_speed,
                    "rationale": rationale,
                    "rag_citations": citations,
                }

            sk_status = await invoke_semantic_kernel_status()
            llm_summary = ""
            llm_provider = "deterministic"
            if use_llm_reasoning:
                rules = rag.query(f"{engine.scenario.value} {weather['condition']} {trigger_reason}", top_k=2)
                rules_text = "\n".join(r.content for r in rules)
                compact_plans = {
                    k: {"speed": p["proposed_speed_kmh"], "rationale": p["rationale"]}
                    for k, p in plans.items()
                }
                prompt = (
                    f"Trigger: {trigger_reason}. Location: {engine.location_name}. "
                    f"Weather: {weather['condition']} (rain={weather['rain_mm']}mm, friction={weather['road_friction']}, "
                    f"braking_mult={weather['braking_multiplier']}x).\n"
                    f"SemanticKernel Fleet Snapshot: {sk_status}\n"
                    f"Proposed Plans: {compact_plans}\n"
                    f"Applicable Rules:\n{rules_text}\n"
                    "Explain the tactical path & speed decision in 2 crisp sentences."
                )
                llm_summary, llm_provider = await call_gemini_with_groq_failover(
                    prompt,
                    system_instruction="You are an autonomous vehicle Path Planner AI. Be concise, quantitative, and safety-first.",
                )

            return {
                "plans": plans,
                "sk_status": sk_status,
                "llm_summary": llm_summary,
                "llm_provider": llm_provider,
                "trigger_reason": trigger_reason,
            }
