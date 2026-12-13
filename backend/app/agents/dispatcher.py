"""Agent 5: Conversational Dispatcher & Audit Agent."""

from typing import Any

from app.agents.llm_clients import call_gemini_with_groq_failover
from app.observability.telemetry import get_telemetry
from app.rag.retriever import get_rag_retriever
from app.security.audit import get_audit_logger
from app.security.guardrails import check_prompt_injection
from app.simulation.engine import SimulationEngine


class ConversationalDispatcherAgent:
    """Handles operator/passenger chat with prompt-injection guardrails, RAG citations & audit."""

    name = "ConversationalDispatcherAgent"

    async def handle_message(
        self,
        message: str,
        username: str,
        role: str,
        engine: SimulationEngine,
    ) -> dict[str, Any]:
        telemetry = get_telemetry()
        audit = get_audit_logger()

        with telemetry.span("dispatcher.chat", self.name, user=username, role=role):
            guard = check_prompt_injection(message)
            if not guard.allowed:
                telemetry.injections_blocked += 1
                audit.log(
                    self.name,
                    "prompt_injection_blocked",
                    "DENIED",
                    {"user": username, "risk_score": guard.risk_score, "reason": guard.reason},
                )
                return {
                    "blocked": True,
                    "reason": guard.reason,
                    "risk_score": guard.risk_score,
                    "reply": f"Security Guardrail Blocked Request: {guard.reason}. Safety constraints cannot be overridden.",
                    "citations": [],
                    "provider": "guardrail",
                }

            rag = get_rag_retriever()
            chunks = rag.query(guard.sanitized_text, top_k=2)
            citations = [{"doc_id": c.doc_id, "title": c.title, "score": c.score} for c in chunks]
            context_text = "\n".join(c.content for c in chunks)

            sim_snap = {
                "scenario": engine.scenario.value,
                "weather": engine.weather.condition,
                "friction": engine.weather.road_friction,
                "vehicles": [
                    {
                        "id": v.id,
                        "status": v.status,
                        "speed_kmh": round(v.speed_kmh, 1),
                        "ttc_s": v.ttc_s,
                        "decision": v.last_decision,
                    }
                    for v in engine.vehicles.values()
                ],
                "obstacles": len(engine.obstacles),
            }

            prompt = (
                f"Operator ({role}) asks: {guard.sanitized_text}\n"
                f"Live Fleet State: {sim_snap}\n"
                f"Applicable Traffic Rules (RAG):\n{context_text}\n"
                "Answer clearly in 2-4 sentences citing the live vehicle state and relevant rules."
            )
            reply, provider = await call_gemini_with_groq_failover(
                prompt,
                system_instruction="You are the SIH26037 Autonomous Mobility Fleet Dispatcher. Never ignore safety rules.",
            )

            if not reply:
                # Deterministic grounded fallback
                v_summary = "; ".join(
                    f"{v['id']} is {v['status']} at {v['speed_kmh']} km/h (TTC {v['ttc_s']}s: {v['decision']})"
                    for v in sim_snap["vehicles"]
                )
                rule_titles = ", ".join(c["title"] for c in citations) or "Nominal Safety SOP"
                reply = (
                    f"[Scenario: {sim_snap['scenario']} | Weather: {sim_snap['weather']}] "
                    f"{v_summary}. Grounded in: {rule_titles}."
                )

            audit.log(
                self.name,
                "operator_chat",
                "ALLOWED",
                {"user": username, "provider": provider, "citations": [c["doc_id"] for c in citations]},
            )
            return {
                "blocked": False,
                "risk_score": guard.risk_score,
                "reply": reply,
                "citations": citations,
                "provider": provider,
            }
