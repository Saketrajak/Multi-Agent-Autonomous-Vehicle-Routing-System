"""Automated Living PDF Generator for SIH 2026 (SIH26037) — Group 23."""

from datetime import datetime
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
DOCS_DIR.mkdir(parents=True, exist_ok=True)


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("CustomTitle", parent=base["Title"], fontSize=19, leading=23, textColor=colors.HexColor("#0F172A"), spaceAfter=8),
        "subtitle": ParagraphStyle("CustomSub", parent=base["Normal"], fontSize=10.5, textColor=colors.HexColor("#475569"), spaceAfter=14),
        "h1": ParagraphStyle("H1", parent=base["Heading1"], fontSize=13.5, leading=17, textColor=colors.HexColor("#1D4ED8"), spaceBefore=12, spaceAfter=6),
        "body": ParagraphStyle("Body", parent=base["Normal"], fontSize=9.6, leading=13.8, textColor=colors.HexColor("#1E293B"), spaceAfter=6),
    }


def _styled_table(data: list[list], col_widths: list[float]) -> Table:
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.4),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return t


LEARNING_ITEMS = [
    {"name": "MapLibre GL JS + OSRM", "how": "Renders real CARTO/OSM street maps with WGS84 vehicle markers, sensor cones, and OSRM street-following routes.", "where": "frontend/src/components/MapLibreSim.tsx & backend/app/simulation/road_network.py", "why": "Replaces toy grids with industry-standard Ola/Uber-grade geospatial simulation."},
    {"name": "Weather Braking Physics", "how": "Fetches live rain/visibility via OpenWeatherMap and scales tire-road friction (mu) and stopping distance (d = v*t + v^2/2mug).", "where": "backend/app/simulation/engine.py", "why": "Makes environmental perception visibly impact vehicle braking envelopes on the map."},
    {"name": "LangGraph StateGraph", "how": "Orchestrates Perception -> Planner -> Safety -> FleetV2V with MemorySaver checkpointing and conditional retry on veto.", "where": "backend/app/agents/graph.py", "why": "Enables cyclic multi-agent reasoning with deterministic failure recovery."},
    {"name": "MCP Client-Server", "how": "Dispatches compute_osrm_path, get_vehicle_telemetry, and broadcast_v2v_alert through FastMCP with latency logging.", "where": "backend/app/mcp_server/server.py & client.py", "why": "Demonstrates standardized, auditable tool calling over Model Context Protocol."},
    {"name": "Hybrid RAG (BM25 + TF-IDF)", "how": "Combines lexical BM25 and dense cosine similarity over MVA/IRC traffic rules and weather/sensor SOPs.", "where": "backend/app/rag/retriever.py", "why": "Grounds agent decisions and operator Q&A in verifiable regulations."},
    {"name": "Semantic Kernel & AutoGen", "how": "Invokes @kernel_function MobilityTools in the live planner and exposes AutoGen multi-agent role specs.", "where": "backend/app/agents/syllabus_adapters.py", "why": "Satisfies syllabus framework requirements alongside LangGraph."},
    {"name": "Cross-Model Verification", "how": "Uses Gemini (20-key rotation) for planning/chat and Groq (7-key rotation) as an independent safety verifier & failover.", "where": "backend/app/agents/llm_clients.py", "why": "Eliminates single-provider rate-limit failures and catches single-model hallucinations."},
    {"name": "Security, Guardrails & Audit", "how": "Enforces JWT+RBAC, prompt-injection detection, WGS84 hallucination bounds, and SHA-256 hash-chained audit logs.", "where": "backend/app/security/", "why": "Protects safety-critical autonomous systems from adversarial overrides."},
]


def build_learning_guide() -> Path:
    out_path = DOCS_DIR / "Learning_Guide_Agentic_AI.pdf"
    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=0.65 * inch, rightMargin=0.65 * inch)
    s = _styles()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    story = [
        Paragraph("Agentic AI & Autonomous Mobility — Engineering Learning Guide", s["title"]),
        Paragraph(f"SIH 2026 (SIH26037) | Group 23 — Saket Rajak (Reg: 12306983, Roll: 65) | Updated: {now}", s["subtitle"]),
        Paragraph(
            "This handbook explains every technology used in this project: <b>What</b> it is, <b>How</b> we implemented it, "
            "<b>Where</b> it lives in the repository, and <b>Why</b> it is used in modern Agentic AI systems.",
            s["body"],
        ),
        Paragraph("1. Core Technology Matrix", s["h1"]),
    ]

    rows = [["Concept / Tool", "How We Utilized It", "Where in Codebase", "Why It Matters"]]
    for item in LEARNING_ITEMS:
        rows.append([
            Paragraph(f"<b>{item['name']}</b>", s["body"]),
            Paragraph(item["how"], s["body"]),
            Paragraph(f"<font face='Courier' size='8'>{item['where']}</font>", s["body"]),
            Paragraph(item["why"], s["body"]),
        ])
    story.append(_styled_table(rows, [1.2 * inch, 2.1 * inch, 1.55 * inch, 1.85 * inch]))
    story.append(PageBreak())
    story.append(Paragraph("2. Event-Driven 3-API Architecture & Failure Recovery", s["h1"]))
    story.append(
        Paragraph(
            "• <b>API 1 — Google Gemini (GEMINI_API_KEYS):</b> Primary tactical planner and conversational dispatcher with round-robin key rotation.<br/>"
            "• <b>API 2 — Groq (GROQ_API_KEYS):</b> Independent secondary LLM for Safety Coordinator cross-checking and automatic failover.<br/>"
            "• <b>API 3 — OpenWeatherMap (OPENWEATHER_API_KEYS):</b> Live weather perception adjusting road friction (mu) and stopping-distance envelopes.<br/>"
            "• <b>Failure Recovery:</b> Includes Sensor Dropout speed capping (20 km/h), WGS84 Hallucination Veto + OSRM safe reroute, and LLM timeout deterministic fallback.",
            s["body"],
        )
    )
    doc.build(story)
    return out_path


def build_project_report() -> Path:
    out_path = DOCS_DIR / "Project_Report_SIH26037.pdf"
    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=0.65 * inch, rightMargin=0.65 * inch)
    s = _styles()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    story = [
        Paragraph("PROJECT REPORT: AUTONOMOUS ROAD PATH-PLANNING COORDINATION AGENT", s["title"]),
        Paragraph(f"SIH 2026 Problem ID: SIH26037 | Group 23 | Saket Rajak (Reg: 12306983, Roll: 65) | {now}", s["subtitle"]),
        Paragraph("1. Executive Summary", s["h1"]),
        Paragraph(
            "This project delivers a full-stack, real-world geo-spatial Agentic Mobility Operations Center. "
            "Five specialized agents collaborate asynchronously over an asyncio EventBus, orchestrated via LangGraph "
            "with Semantic Kernel & AutoGen adapters, FastMCP tool dispatch, Hybrid BM25+TF-IDF RAG, and a MapLibre GL JS + OSRM frontend.",
            s["body"],
        ),
        Paragraph("2. Multi-Agent Architecture", s["h1"]),
    ]

    agent_rows = [
        ["Agent", "Responsibility", "Integrations"],
        ["1. Environment Perception", "WGS84 sensor cones, hazard detection & live weather", "OpenWeatherMap API, MapLibre"],
        ["2. Path Planner", "OSRM street routing, RAG rule lookup & tactical reasoning", "MCP Client, SK, Gemini API"],
        ["3. Safety Coordinator", "Weather-scaled TTC, hallucination veto & cross-check", "Groq API, WGS84 Guardrails"],
        ["4. Fleet & V2V Coordinator", "Async intersection deadlock & emergency yield", "AsyncEventBus, MCP V2V Alert"],
        ["5. Conversational Dispatcher", "Operator chat, RAG citations & immutable audit", "Injection Guard, SHA-256 Audit"],
    ]
    story.append(_styled_table(agent_rows, [1.65 * inch, 2.85 * inch, 2.2 * inch]))
    story.append(Spacer(1, 10))
    story.append(Paragraph("3. Verification & Security Controls", s["h1"]))
    story.append(
        Paragraph(
            "• <b>Pytest Verification:</b> Automated tests validate prompt-injection blocking, WGS84 hallucination veto & recovery, "
            "weather-scaled braking physics, MCP tool dispatch, Semantic Kernel execution, and JWT/RBAC permissions.<br/>"
            "• <b>Observability:</b> OpenTelemetry SDK spans track agent latency, safety vetoes, and live API usage.",
            s["body"],
        )
    )
    doc.build(story)
    return out_path


if __name__ == "__main__":
    print("Generated:", build_learning_guide())
    print("Generated:", build_project_report())
