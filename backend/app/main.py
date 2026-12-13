"""FastAPI + WebSockets entrypoint for Autonomous Road Path-Planning Coordination Agent (SIH26037)."""

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.agents.dispatcher import ConversationalDispatcherAgent
from app.agents.graph import get_orchestrator
from app.agents.perception import EnvironmentPerceptionAgent
from app.agents.syllabus_adapters import create_semantic_kernel, get_autogen_agent_specs
from app.config import get_settings
from app.event_bus import get_event_bus
from app.mcp_server.client import get_mcp_dispatcher
from app.observability.telemetry import get_telemetry
from app.rag.retriever import get_rag_retriever
from app.security.audit import get_audit_logger
from app.security.auth import (
    Role,
    UserClaims,
    authenticate_user,
    create_access_token,
    get_current_user,
    require_role,
)
from app.security.guardrails import validate_tool_arguments
from app.simulation.engine import get_simulation_engine
from app.simulation.models import ScenarioType
from app.simulation.road_network import fetch_osm_road_summary, geocode_city


class LoginRequest(BaseModel):
    username: str
    password: str


class SimControlRequest(BaseModel):
    action: str = Field(..., pattern="^(start|pause|reset|scenario)$")
    scenario: ScenarioType | None = None


class LocationRequest(BaseModel):
    query: str


class RouteRequest(BaseModel):
    start_query: str
    end_query: str


class HazardRequest(BaseModel):
    kind: str = Field(..., pattern="^(static_barrier|pedestrian|roadwork|stalled_car)$")
    lat: float
    lng: float


class FailureSimRequest(BaseModel):
    mode: str = Field(..., pattern="^(sensor_dropout|sensor_recover|hallucination)$")


class ChatRequest(BaseModel):
    message: str


class RagQueryRequest(BaseModel):
    question: str
    top_k: int = 3


class WeatherSyncRequest(BaseModel):
    city: str | None = None


class OsmImportRequest(BaseModel):
    lat: float = 12.9756
    lng: float = 77.6066


_ws_clients: set[WebSocket] = set()
_dispatcher = ConversationalDispatcherAgent()
_perception = EnvironmentPerceptionAgent()
_last_llm_ts: float = 0.0


async def _trigger_event_llm(reason: str, inject_hallucination: bool = False) -> dict[str, Any]:
    global _last_llm_ts
    _last_llm_ts = time.monotonic()
    return await get_orchestrator().run_cycle(
        use_llm=True,
        inject_hallucination=inject_hallucination,
        trigger_reason=reason,
    )


async def _simulation_loop() -> None:
    """Background 20Hz geo-physics loop + event-driven LangGraph & periodic LLM reasoning."""
    global _last_llm_ts
    engine = get_simulation_engine()
    orchestrator = get_orchestrator()
    tick_counter = 0

    while True:
        if engine.running:
            engine.step(dt=0.05)
            tick_counter += 1
            if tick_counter % 4 == 0:
                now = time.monotonic()
                # Automatically run live Gemini + Groq cross-check every ~20s when clients are watching
                use_llm = bool(_ws_clients) and (now - _last_llm_ts > 20.0)
                if use_llm:
                    _last_llm_ts = now
                await orchestrator.run_cycle(
                    use_llm=use_llm,
                    trigger_reason="event_driven_monitor" if use_llm else "periodic",
                )

        if _ws_clients:
            payload = {
                "type": "sim_frame",
                "sim": engine.snapshot(),
                "traces": list(orchestrator.recent_traces)[-6:][::-1],
                "events": get_event_bus().recent_events(8),
                "mcp_calls": get_mcp_dispatcher().recent_calls(8),
            }
            dead: list[WebSocket] = []
            for ws in list(_ws_clients):
                try:
                    await ws.send_json(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                _ws_clients.discard(ws)

        await asyncio.sleep(0.05)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    create_semantic_kernel()
    engine = get_simulation_engine()
    await engine.load_scenario_async(engine.scenario)
    await _perception.sync_live_weather(engine)
    get_audit_logger().log("System", "startup", "OK", {"app": get_settings().app_name})
    task = asyncio.create_task(_simulation_loop())
    try:
        yield
    finally:
        task.cancel()


settings = get_settings()
app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/api/auth/login")
async def login(req: LoginRequest) -> dict[str, Any]:
    claims = authenticate_user(req.username, req.password)
    if not claims:
        get_audit_logger().log("Auth", "login_failed", "DENIED", {"username": req.username})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token = create_access_token(claims)
    get_audit_logger().log("Auth", "login_success", "ALLOWED", {"username": claims.sub, "role": claims.role.value})
    return {"access_token": token, "token_type": "bearer", "role": claims.role.value, "username": claims.sub}


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "healthy",
        "project": settings.app_name,
        "group": settings.group_id,
        "external_apis": settings.api_status(),
        "autogen_specs": get_autogen_agent_specs(),
    }


@app.get("/api/sim/state")
async def get_sim_state() -> dict[str, Any]:
    return get_simulation_engine().snapshot()


@app.post("/api/sim/control")
async def control_sim(
    req: SimControlRequest,
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    engine = get_simulation_engine()
    if req.action == "start":
        engine.running = True
    elif req.action == "pause":
        engine.running = False
    elif req.action == "reset":
        await engine.load_scenario_async(engine.scenario)
    elif req.action == "scenario" and req.scenario:
        await engine.load_scenario_async(req.scenario)
        asyncio.create_task(_trigger_event_llm(f"scenario_switch:{req.scenario.value}"))

    get_audit_logger().log(user.sub, f"sim_{req.action}", "OK", {"scenario": engine.scenario.value})
    return {"status": "ok", "running": engine.running, "scenario": engine.scenario.value}


@app.post("/api/sim/location")
async def set_location(
    req: LocationRequest,
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    geo = await geocode_city(req.query)
    engine = get_simulation_engine()
    await engine.load_scenario_async(
        engine.scenario,
        center_lat=geo["lat"],
        center_lng=geo["lng"],
        location_name=geo["name"],
    )
    await _perception.sync_live_weather(engine, req.query)
    get_audit_logger().log(user.sub, "location_change", "OK", geo)
    asyncio.create_task(_trigger_event_llm(f"location_change:{req.query}"))
    return {"status": "ok", "location": geo, "weather": engine.weather.to_dict()}


@app.post("/api/sim/route")
async def set_custom_route(
    req: RouteRequest,
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    """Geocode Start (A) & Destination (B), fuse OSRM + OpenWeather + RAG + Gemini/Groq."""
    start_geo, end_geo = await asyncio.gather(geocode_city(req.start_query), geocode_city(req.end_query))
    engine = get_simulation_engine()
    await _perception.sync_live_weather(engine, req.start_query)
    route_info = await engine.set_custom_route(
        start_name=start_geo["name"],
        start_lat=start_geo["lat"],
        start_lng=start_geo["lng"],
        end_name=end_geo["name"],
        end_lat=end_geo["lat"],
        end_lng=end_geo["lng"],
    )
    get_audit_logger().log(user.sub, "custom_route", "OK", route_info)
    asyncio.create_task(_trigger_event_llm(f"custom_route:{req.start_query}->{req.end_query}"))
    return {"status": "ok", "route": route_info, "weather": engine.weather.to_dict(), "popup": engine.latest_decision_popup}


@app.post("/api/sim/hazard")
async def inject_hazard(
    req: HazardRequest,
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    ok, msg = validate_tool_arguments("inject_hazard", req.model_dump())
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    obs = get_simulation_engine().inject_hazard(req.kind, req.lat, req.lng)
    get_audit_logger().log(user.sub, "inject_hazard", "OK", obs.to_dict())
    asyncio.create_task(_trigger_event_llm(f"hazard_spawned:{req.kind}"))
    return {"status": "injected", "obstacle": obs.to_dict()}


@app.post("/api/sim/failure")
async def simulate_failure(
    req: FailureSimRequest,
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    engine = get_simulation_engine()
    if req.mode == "sensor_dropout":
        engine.set_sensor_degraded(True)
        engine.emit_decision_popup(
            title="Sensor Dropout Fail-Safe Activated",
            what_it_did="Capped all autonomous vehicles to <= 20 km/h and shrank sensor cone to 55m.",
            why_it_did="LiDAR/camera telemetry degraded; SafetyCoordinator enforced SOP 2 fail-safe.",
            vehicle_id="FLEET",
            severity="critical",
            apis_used=["Perception", "SafetyGuard", "RAG"],
        )
        get_audit_logger().log(user.sub, "failure_sim", "SENSOR_DROPOUT", {})
        trace = await _trigger_event_llm("sensor_dropout_failsafe")
        return {"status": "sensor_dropout_active", "trace": trace}
    if req.mode == "sensor_recover":
        engine.set_sensor_degraded(False)
        get_audit_logger().log(user.sub, "failure_sim", "SENSOR_RECOVERED", {})
        return {"status": "sensors_nominal"}
    # Hallucination injection test -> SafetyCoordinator vetoes and recovers
    get_audit_logger().log(user.sub, "failure_sim", "HALLUCINATION_INJECTED", {})
    trace = await _trigger_event_llm("hallucination_recovery_test", inject_hallucination=True)
    return {"status": "hallucination_caught_and_recovered", "trace": trace}


@app.post("/api/sim/weather/sync")
async def sync_weather(
    req: WeatherSyncRequest,
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    weather = await _perception.sync_live_weather(get_simulation_engine(), req.city)
    get_simulation_engine().emit_decision_popup(
        title=f"Weather Physics Updated ({weather['condition']})",
        what_it_did=f"Adjusted tire friction to μ={weather['road_friction']} and braking envelope to {weather['braking_multiplier']}×.",
        why_it_did=f"OpenWeatherMap reported {weather['condition']} ({weather['rain_mm']}mm rain, {weather['visibility_m']}m vis).",
        vehicle_id="FLEET",
        severity="warning" if weather["road_friction"] < 0.7 else "info",
        apis_used=["OpenWeather", "Perception", "RAG"],
    )
    get_audit_logger().log(user.sub, "weather_sync", "OK", weather)
    asyncio.create_task(_trigger_event_llm(f"weather_update:{weather['condition']}"))
    return weather


@app.post("/api/sim/import-osm")
async def import_osm(
    req: OsmImportRequest,
    _user: UserClaims = Depends(get_current_user),
) -> dict[str, Any]:
    return await fetch_osm_road_summary(req.lat, req.lng)


@app.post("/api/agents/step-llm")
async def run_llm_cycle(
    user: UserClaims = Depends(require_role(Role.ADMIN, Role.OPERATOR)),
) -> dict[str, Any]:
    trace = await _trigger_event_llm("manual_llm_crosscheck")
    get_audit_logger().log(user.sub, "llm_agent_cycle", "OK", {"cycle_id": trace["cycle_id"]})
    return trace


@app.get("/api/agents/traces")
async def get_traces() -> dict[str, Any]:
    return {
        "traces": list(get_orchestrator().recent_traces)[::-1],
        "events": get_event_bus().recent_events(20),
        "mcp_calls": get_mcp_dispatcher().recent_calls(15),
    }


@app.post("/api/chat")
async def chat_dispatcher(
    req: ChatRequest,
    user: UserClaims = Depends(get_current_user),
) -> dict[str, Any]:
    return await _dispatcher.handle_message(req.message, user.sub, user.role.value, get_simulation_engine())


@app.post("/api/rag/query")
async def query_rag(req: RagQueryRequest) -> dict[str, Any]:
    chunks = get_rag_retriever().query(req.question, top_k=req.top_k)
    return {"results": [c.__dict__ for c in chunks]}


@app.get("/api/telemetry/metrics")
async def get_metrics() -> dict[str, Any]:
    return get_telemetry().summary()


@app.get("/api/audit/logs")
async def get_audit_logs(limit: int = 40) -> dict[str, Any]:
    logger = get_audit_logger()
    valid, count = logger.verify_chain()
    return {"chain_valid": valid, "verified_count": count, "entries": logger.recent(limit)}


@app.websocket("/ws/simulation")
async def ws_simulation(websocket: WebSocket) -> None:
    await websocket.accept()
    _ws_clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        _ws_clients.discard(websocket)
