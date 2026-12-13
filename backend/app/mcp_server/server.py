"""Model Context Protocol (MCP) Server for Geo-Spatial Autonomous Mobility Tools."""

from typing import Any

from mcp.server.fastmcp import FastMCP

from app.rag.retriever import get_rag_retriever
from app.simulation.engine import get_simulation_engine
from app.simulation.road_network import fetch_osrm_route

mcp = FastMCP("SIH26037-Autonomous-Mobility-MCP")


@mcp.tool()
async def compute_osrm_path(vehicle_id: str) -> dict[str, Any]:
    """Compute street-following OSRM route avoiding active geo-hazards."""
    engine = get_simulation_engine()
    v = engine.vehicles.get(vehicle_id)
    if not v:
        return {"error": f"Vehicle '{vehicle_id}' not found"}
    path, source = await fetch_osrm_route(v.lat, v.lng, v.goal_lat, v.goal_lng, engine.obstacles)
    return {"vehicle_id": vehicle_id, "waypoints": path, "waypoint_count": len(path), "route_source": source}


@mcp.tool()
def get_vehicle_telemetry(vehicle_id: str) -> dict[str, Any]:
    """Read live WGS84 position, speed, heading, TTC, and stopping distance of a vehicle."""
    engine = get_simulation_engine()
    v = engine.vehicles.get(vehicle_id)
    if not v:
        return {"error": f"Vehicle '{vehicle_id}' not found"}
    return v.to_dict()


@mcp.tool()
def get_environment_weather() -> dict[str, Any]:
    """Return current road weather, visibility (m), tire friction, and braking multiplier."""
    return get_simulation_engine().weather.to_dict()


@mcp.tool()
def broadcast_v2v_alert(sender_id: str, alert_type: str, message: str) -> dict[str, Any]:
    """Broadcast a Vehicle-to-Vehicle (V2V) safety alert to nearby autonomous vehicles."""
    return {"status": "broadcasted", "sender_id": sender_id, "alert_type": alert_type, "message": message}


@mcp.tool()
def query_traffic_regulations(topic: str) -> dict[str, Any]:
    """Query the Hybrid RAG knowledge base for traffic rules and safety SOPs."""
    hits = get_rag_retriever().query(topic, top_k=2)
    return {"topic": topic, "citations": [{"doc_id": h.doc_id, "title": h.title, "score": h.score} for h in hits]}


if __name__ == "__main__":
    mcp.run()
