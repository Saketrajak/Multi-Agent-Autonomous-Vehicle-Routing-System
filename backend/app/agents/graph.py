"""LangGraph StateGraph Multi-Agent Orchestration with Memory & Failure Recovery."""

from collections import deque
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agents.fleet_v2v import FleetV2VCoordinatorAgent
from app.agents.perception import EnvironmentPerceptionAgent
from app.agents.planner import PathPlannerAgent
from app.agents.safety import SafetyCoordinatorAgent
from app.mcp_server.client import get_mcp_dispatcher
from app.observability.telemetry import get_telemetry
from app.simulation.engine import get_simulation_engine


class MobilityGraphState(TypedDict):
    cycle_id: int
    use_llm: bool
    inject_hallucination: bool
    trigger_reason: str
    perception: dict[str, Any]
    planner_output: dict[str, Any]
    safety_output: dict[str, Any]
    v2v_output: dict[str, Any]
    retries: int
    trace_log: list[str]


class MultiAgentOrchestrator:
    """Compiles and executes the LangGraph StateGraph coordinating all agents."""

    def __init__(self) -> None:
        self.perception_agent = EnvironmentPerceptionAgent()
        self.planner_agent = PathPlannerAgent()
        self.safety_agent = SafetyCoordinatorAgent()
        self.v2v_agent = FleetV2VCoordinatorAgent()
        self.memory = MemorySaver()
        self.recent_traces: deque[dict[str, Any]] = deque(maxlen=40)
        self._cycle_counter = 0
        self.graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(MobilityGraphState)

        async def node_perception(state: MobilityGraphState) -> dict[str, Any]:
            engine = get_simulation_engine()
            snap = await self.perception_agent.perceive(engine)
            return {
                "perception": snap,
                "trace_log": state["trace_log"]
                + [f"[Perception] {snap['obstacle_count']} hazards | {snap['weather']['condition']} (mu={snap['weather']['road_friction']})"],
            }

        async def node_planner(state: MobilityGraphState) -> dict[str, Any]:
            engine = get_simulation_engine()
            # Only inject hallucination on first attempt; retry recovers cleanly!
            do_hallucinate = state["inject_hallucination"] and state["retries"] == 0
            plan = await self.planner_agent.plan(
                engine,
                state["perception"],
                use_llm_reasoning=state["use_llm"],
                inject_hallucination=do_hallucinate,
                trigger_reason=state["trigger_reason"],
            )
            return {
                "planner_output": plan,
                "trace_log": state["trace_log"]
                + [f"[Planner:{plan['llm_provider']}] Planned {len(plan['plans'])} OSRM routes via MCP+SK"],
            }

        async def node_safety(state: MobilityGraphState) -> dict[str, Any]:
            engine = get_simulation_engine()
            safety = await self.safety_agent.verify_and_apply(
                engine, state["perception"], state["planner_output"], cross_check_with_groq=state["use_llm"]
            )
            tag = "VETOED & RECOVERED" if safety["vetoed"] else "APPROVED"
            return {
                "safety_output": safety,
                "retries": state["retries"] + (1 if safety["vetoed"] else 0),
                "trace_log": state["trace_log"] + [f"[Safety] {tag} trajectories"],
            }

        async def node_v2v(state: MobilityGraphState) -> dict[str, Any]:
            engine = get_simulation_engine()
            v2v = await self.v2v_agent.coordinate(engine)
            msg = ", ".join(v2v["v2v_actions"]) if v2v["v2v_actions"] else "Corridor clear"
            return {
                "v2v_output": v2v,
                "trace_log": state["trace_log"] + [f"[FleetV2V] {msg}"],
            }

        def route_after_safety(state: MobilityGraphState) -> str:
            if state["safety_output"].get("vetoed") and state["retries"] < 2:
                return "planner"
            return "fleet_v2v"

        builder.add_node("perception", node_perception)
        builder.add_node("planner", node_planner)
        builder.add_node("safety", node_safety)
        builder.add_node("fleet_v2v", node_v2v)

        builder.add_edge(START, "perception")
        builder.add_edge("perception", "planner")
        builder.add_edge("planner", "safety")
        builder.add_conditional_edges("safety", route_after_safety, {"planner": "planner", "fleet_v2v": "fleet_v2v"})
        builder.add_edge("fleet_v2v", END)

        return builder.compile(checkpointer=self.memory)

    async def run_cycle(
        self,
        use_llm: bool = False,
        inject_hallucination: bool = False,
        trigger_reason: str = "periodic",
    ) -> dict[str, Any]:
        self._cycle_counter += 1
        get_telemetry().total_cycles += 1

        init_state: MobilityGraphState = {
            "cycle_id": self._cycle_counter,
            "use_llm": use_llm,
            "inject_hallucination": inject_hallucination,
            "trigger_reason": trigger_reason,
            "perception": {},
            "planner_output": {},
            "safety_output": {},
            "v2v_output": {},
            "retries": 0,
            "trace_log": [],
        }
        cycle_id = init_state["cycle_id"]
        config = {"configurable": {"thread_id": "sih26037-main-fleet"}}
        result = await self.graph.ainvoke(init_state, config=config)

        trace_entry = {
            "cycle_id": cycle_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "trigger_reason": trigger_reason,
            "steps": result["trace_log"],
            "vetoed": result["safety_output"].get("vetoed", False),
            "llm_summary": result["planner_output"].get("llm_summary", ""),
            "llm_provider": result["planner_output"].get("llm_provider", "deterministic"),
            "groq_cross_check": result["safety_output"].get("groq_cross_check", ""),
            "sk_status": result["planner_output"].get("sk_status", ""),
        }
        if trace_entry["llm_summary"] and not trace_entry["vetoed"]:
            get_simulation_engine().emit_decision_popup(
                title=f"AI Tactical Plan ({trace_entry['llm_provider'].upper()})",
                what_it_did=trace_entry["llm_summary"],
                why_it_did=f"Trigger: {trigger_reason} | Groq Safety Check: {trace_entry['groq_cross_check'] or 'Verified SAFE'}",
                vehicle_id="FLEET",
                severity="info",
                apis_used=["Gemini", "Groq", "OSRM", "OpenWeather", "RAG", "MCP"],
            )
        self.recent_traces.append(trace_entry)
        return trace_entry


_orchestrator = MultiAgentOrchestrator()


def get_orchestrator() -> MultiAgentOrchestrator:
    return _orchestrator
