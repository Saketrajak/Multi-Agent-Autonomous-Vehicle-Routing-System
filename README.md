<div align="center">

# Autonomous Mobility Coordination Agent (SIH26037)

**A Production-Oriented Multi-Agent Autonomous Vehicle Path-Planning, Collision-Avoidance & Safety Coordination System**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-StateGraph-1C3C3C)](https://langchain-ai.github.io/langgraph/)
[![Next.js](https://img.shields.io/badge/Next.js-15.5-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![MapLibre](https://img.shields.io/badge/MapLibre-GL_JS-396CB2)](https://maplibre.org)
[![MCP](https://img.shields.io/badge/MCP-FastMCP-7C3AED)](https://modelcontextprotocol.io)

<br/><br/>

<img src="docs/animated_hero.svg" alt="Live Autonomous Mobility Simulation Banner" width="100%" />

</div>

---

## Project Summary

**Autonomous Mobility Coordination Agent** is an event-driven, 5-agent mobility platform that plans street-level routes, coordinates multi-vehicle collision avoidance, and enforces real-time safety guardrails on an interactive **MapLibre GL JS + OSRM** geospatial simulation.

- **Multi-Agent Orchestration:** Architected a 5-agent autonomous path-planning and collision-avoidance system using **LangGraph (`StateGraph`)**, **Semantic Kernel**, and **AutoGen** over an async event bus, integrating **FastMCP** tools with 20Hz **OSRM**, **OpenWeatherMap**, and **MapLibre GL JS** geospatial simulation.
- **Resilient Multi-LLM & RAG Pipeline:** Engineered a multi-LLM reasoning pipeline combining **Google Gemini** (key rotation), **Hybrid BM25/TF-IDF RAG** (MVA/IRC traffic laws), and an independent **Groq** verifier for cross-model hallucination checks, automatic failover, and weather-scaled braking physics.
- **Safety, Security & Observability:** Implemented AI safety and observability controls: **JWT/RBAC**, prompt-injection guardrails, WGS84 trajectory validation with A\*/OSRM fail-safe recovery, **SHA-256 hash-chained audit logs**, and **OpenTelemetry** tracing, all verified via `pytest`.

---

## Visual System & Data Flow

<p align="center">
  <img src="docs/data_flow_diagram.svg" alt="System & API Data Flow Diagram" width="100%" />
</p>

### Multi-Agent Coordination Architecture

```mermaid
flowchart TB
    UI["Next.js 15 + MapLibre GL JS Operations Center\nCARTO Vector Map • 20Hz Telemetry • AI Decision Pop-Ups"]
    GW["FastAPI + WebSockets + JWT / RBAC Gateway"]
    BUS["Asyncio Event-Driven Pub/Sub Bus"]

    subgraph Agents["5-Agent Coordination Layer (LangGraph StateGraph + SK & AutoGen)"]
        A1["1. Environment Perception Agent\nWGS84 Sensor Cones + OpenWeatherMap Friction (μ)"]
        A2["2. Path Planner Agent\nOSRM Routing + Hybrid RAG + Gemini (Key Rotation)"]
        A3["3. Safety Coordinator Agent\nWeather-Scaled TTC + Hallucination Veto + Groq Verifier"]
        A4["4. Fleet & V2V Coordinator Agent\nAsync Deadlock & Emergency Ambulance Yield"]
        A5["5. Conversational Dispatcher Agent\nOperator Chat + Prompt-Injection Guard + Audit"]
    end

    MCP["FastMCP Server & Client\ncompute_osrm_path • get_vehicle_telemetry • broadcast_v2v_alert"]
    RAG["Hybrid RAG (BM25 + TF-IDF)\nMVA 194E • IRC:103-2012 • Weather & Sensor SOPs"]
    SIM["20Hz WGS84 Physics Engine\nd = v·t_react + v² / (2·μ·g)"]

    UI <-->|REST + WS| GW
    GW <--> BUS
    BUS <--> Agents
    A2 <-->|MCP Dispatch| MCP
    A2 <-->|Citations| RAG
    A5 <-->|Citations| RAG
    Agents <--> SIM
```

---

## Key Features

| Capability | Implementation | Location |
| :--- | :--- | :--- |
| **5 Specialized Agents** | Perception, Path Planner, Safety Coordinator, Fleet V2V, Conversational Dispatcher | [`backend/app/agents/`](backend/app/agents/) |
| **Hybrid Agentic Stack** | LangGraph `StateGraph` + `MemorySaver`, Semantic Kernel `@kernel_function`, AutoGen specs | [`graph.py`](backend/app/agents/graph.py), [`syllabus_adapters.py`](backend/app/agents/syllabus_adapters.py) |
| **Real-World Geo-Simulation** | 20Hz WGS84 kinematics, OSRM street routing, Nominatim geocoding, CARTO Vector GL map | [`engine.py`](backend/app/simulation/engine.py), [`MapLibreSim.tsx`](frontend/src/components/MapLibreSim.tsx) |
| **3+ External APIs + Resilience** | Gemini (key rotation), Groq (cross-check & failover), OpenWeatherMap (live friction `μ`) | [`llm_clients.py`](backend/app/agents/llm_clients.py) |
| **MCP Tool Protocol** | FastMCP server & client dispatcher with schema guardrails and latency tracking | [`server.py`](backend/app/mcp_server/server.py), [`client.py`](backend/app/mcp_server/client.py) |
| **Hybrid RAG Knowledge Base** | BM25 + TF-IDF cosine retrieval over Motor Vehicles Act & IRC safety SOPs | [`retriever.py`](backend/app/rag/retriever.py) |
| **Security & Auditability** | JWT + RBAC (`admin`, `operator`, `viewer`), prompt-injection guard, SHA-256 audit chain | [`backend/app/security/`](backend/app/security/) |
| **Observability & Living Docs** | OpenTelemetry SDK spans + automated PDF Learning Guide & Project Report | [`telemetry.py`](backend/app/observability/telemetry.py), [`generate_pdfs.py`](scripts/generate_pdfs.py) |

---

## Repository Structure

```text
├── backend/
│   ├── app/
│   │   ├── agents/          # 5 agents, LangGraph StateGraph, SK/AutoGen adapters, multi-LLM client
│   │   ├── mcp_server/      # FastMCP server & protocol client dispatcher
│   │   ├── rag/             # Hybrid BM25 + TF-IDF retriever & traffic/safety markdown KB
│   │   ├── security/        # JWT/RBAC auth, prompt-injection & WGS84 guardrails, SHA-256 audit log
│   │   ├── observability/   # OpenTelemetry spans & live metrics store
│   │   ├── simulation/      # 20Hz WGS84 physics engine & OSRM/Nominatim/Overpass geo-routing
│   │   └── main.py          # FastAPI REST + WebSocket server
│   ├── tests/               # Automated pytest suite (8/8 tests)
│   ├── .env.example         # Environment variable template
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── app/             # Next.js 15 Map-First Operations Center
│   │   ├── components/      # MapLibre GL JS simulation component
│   │   └── types/           # TypeScript telemetry & popup interfaces
│   ├── package.json
│   └── vercel.json
├── docs/
│   ├── data_flow_diagram.svg
│   ├── Learning_Guide_Agentic_AI.pdf
│   └── Project_Report_SIH26037.pdf
├── scripts/
│   └── generate_pdfs.py
└── docker-compose.yml
```

---

## Quick Start

### 1. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env   # Add GEMINI_API_KEY, GROQ_API_KEY, OPENWEATHER_API_KEY (or run in fallback mode)
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 2. Frontend Setup (Next.js + MapLibre GL JS)
```powershell
cd frontend
npm install
npm run dev
```
Open **http://localhost:3000** for the live Operations Center and **http://127.0.0.1:8000/docs** for the Swagger API docs.

### 3. Run Tests & Regenerate PDFs
```powershell
$env:PYTHONPATH="backend"; backend\.venv\Scripts\pytest.exe backend\tests -v
backend\.venv\Scripts\python.exe scripts\generate_pdfs.py
```

---

## Documentation
- **[Engineering Learning Guide (PDF)](docs/Learning_Guide_Agentic_AI.pdf)** — Concept-by-concept breakdown (What, How, Where, Why) of every Agentic AI technology used.
- **[Formal Project Report (PDF)](docs/Project_Report_SIH26037.pdf)** — Architecture, multi-agent design, security controls, and verification results.
