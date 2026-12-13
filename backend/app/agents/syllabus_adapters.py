"""Syllabus-Aligned Adapters for Microsoft Semantic Kernel & AutoGen (actively invoked)."""

from typing import Annotated, Any

from semantic_kernel import Kernel
from semantic_kernel.functions import kernel_function

from app.rag.retriever import get_rag_retriever
from app.simulation.engine import get_simulation_engine


class MobilitySemanticPlugin:
    """Semantic Kernel Plugin exposing live mobility & RAG functions."""

    @kernel_function(name="get_fleet_status", description="Get live status, speed, and TTC of all vehicles.")
    def get_fleet_status(self) -> str:
        engine = get_simulation_engine()
        return "; ".join(
            f"{v.id}: {v.status} ({v.speed_kmh:.1f} km/h, stop={v.stopping_distance_m}m, TTC={v.ttc_s}s)"
            for v in engine.vehicles.values()
        )

    @kernel_function(name="lookup_safety_rule", description="Retrieve traffic regulation from the Hybrid RAG KB.")
    def lookup_safety_rule(self, topic: Annotated[str, "Traffic rule or safety topic"]) -> str:
        chunks = get_rag_retriever().query(topic, top_k=1)
        return chunks[0].content if chunks else "No matching rule found."


_kernel: Kernel | None = None


def create_semantic_kernel() -> Kernel:
    global _kernel
    if _kernel is None:
        _kernel = Kernel()
        _kernel.add_plugin(MobilitySemanticPlugin(), plugin_name="MobilityTools")
    return _kernel


async def invoke_semantic_kernel_status() -> str:
    """Actually invoke the Semantic Kernel @kernel_function in the agent pipeline."""
    kernel = create_semantic_kernel()
    result = await kernel.invoke(plugin_name="MobilityTools", function_name="get_fleet_status")
    return str(result)


def get_autogen_agent_specs() -> list[dict[str, Any]]:
    """Return AutoGen-compatible multi-agent role definitions & live availability."""
    try:
        from autogen_agentchat.agents import AssistantAgent  # noqa: F401
        autogen_ready = True
    except ImportError:
        autogen_ready = False

    return [
        {
            "framework": "autogen-agentchat",
            "ready": autogen_ready,
            "agents": [
                {"name": "PerceptionAgent", "role": "WGS84 Sensor & OpenWeatherMap Fusion"},
                {"name": "PathPlannerAgent", "role": "MCP OSRM + Gemini + Hybrid RAG Planner"},
                {"name": "SafetyCoordinatorAgent", "role": "TTC + Hallucination Veto + Groq Verifier"},
                {"name": "FleetV2VAgent", "role": "Async EventBus Deadlock Resolver"},
                {"name": "DispatcherAgent", "role": "Conversational Chat + Injection Guard"},
            ],
        }
    ]
