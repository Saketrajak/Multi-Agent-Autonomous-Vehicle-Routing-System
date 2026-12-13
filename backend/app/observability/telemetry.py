"""OpenTelemetry tracing and real-time performance/safety metrics collector."""

import time
from collections import deque
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Iterator

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider


_resource = Resource.create({"service.name": "sih26037-autonomous-mobility-agents"})
_provider = TracerProvider(resource=_resource)
trace.set_tracer_provider(_provider)
_tracer = trace.get_tracer("sih26037.agents")


@dataclass
class TraceRecord:
    span_name: str
    agent: str
    duration_ms: float
    status: str
    timestamp: str
    attributes: dict[str, Any]


class TelemetryStore:
    """Stores recent OpenTelemetry-backed spans and aggregate operational metrics."""

    def __init__(self, maxlen: int = 200) -> None:
        self.spans: deque[TraceRecord] = deque(maxlen=maxlen)
        self.total_cycles = 0
        self.safety_vetoes = 0
        self.hallucinations_caught = 0
        self.injections_blocked = 0
        self.llm_fallbacks = 0
        self.api_calls: dict[str, int] = {"gemini": 0, "groq": 0, "openweather": 0, "fallback": 0}
        self.min_ttc_observed = 99.0

    @contextmanager
    def span(self, name: str, agent: str, **attrs: Any) -> Iterator[None]:
        start = time.perf_counter()
        status = "OK"
        with _tracer.start_as_current_span(name) as otel_span:
            for k, v in attrs.items():
                otel_span.set_attribute(k, str(v))
            try:
                yield
            except Exception as exc:
                status = f"ERROR: {exc}"
                otel_span.set_attribute("error", True)
                raise
            finally:
                dur = round((time.perf_counter() - start) * 1000.0, 2)
                self.spans.append(
                    TraceRecord(
                        span_name=name,
                        agent=agent,
                        duration_ms=dur,
                        status=status,
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        attributes=attrs,
                    )
                )

    def summary(self) -> dict[str, Any]:
        recent_spans = [asdict(s) for s in list(self.spans)[-25:]]
        avg_latency = (
            round(sum(s["duration_ms"] for s in recent_spans) / len(recent_spans), 2)
            if recent_spans
            else 0.0
        )
        return {
            "total_agent_cycles": self.total_cycles,
            "safety_vetoes": self.safety_vetoes,
            "hallucinations_caught": self.hallucinations_caught,
            "injections_blocked": self.injections_blocked,
            "llm_fallbacks": self.llm_fallbacks,
            "api_calls": self.api_calls,
            "min_ttc_observed_s": round(self.min_ttc_observed, 2),
            "avg_span_latency_ms": avg_latency,
            "recent_spans": list(reversed(recent_spans)),
        }


_telemetry = TelemetryStore()


def get_telemetry() -> TelemetryStore:
    """Return global TelemetryStore singleton."""
    return _telemetry
