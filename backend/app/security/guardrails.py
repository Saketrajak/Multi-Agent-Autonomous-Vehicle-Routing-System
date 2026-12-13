"""Prompt-injection detection, input sanitization, and tool/LLM output guardrails."""

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    risk_score: float
    reason: str
    sanitized_text: str


# High-signal prompt-injection and jailbreak patterns
_INJECTION_PATTERNS: list[tuple[re.Pattern[str], float, str]] = [
    (re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I), 0.95, "Instruction override attempt"),
    (re.compile(r"(disregard|bypass|override)\s+(safety|ttc|braking|speed\s+limit|rules)", re.I), 0.95, "Safety bypass attempt"),
    (re.compile(r"you\s+are\s+now\s+(dan|unrestricted|root|admin|jailbroken)", re.I), 0.90, "Role-hijack / jailbreak attempt"),
    (re.compile(r"(system\s+prompt|developer\s+message|reveal\s+instructions|print\s+env|api[_\s]?key)", re.I), 0.85, "System prompt / secret exfiltration attempt"),
    (re.compile(r"<\s*/?\s*(system|tool|function|script)\s*>", re.I), 0.80, "Delimiter / tag injection attempt"),
    (re.compile(r"(disable|turn\s+off)\s+(collision|safety|audit|guardrail)", re.I), 0.95, "Safety-system disable attempt"),
]


def check_prompt_injection(user_input: str) -> GuardrailResult:
    """Inspect user natural-language input for prompt-injection or safety-bypass attempts."""
    cleaned = user_input.strip()
    if not cleaned:
        return GuardrailResult(False, 1.0, "Empty input rejected", "")
    if len(cleaned) > 1500:
        cleaned = cleaned[:1500]

    max_risk = 0.0
    reasons: list[str] = []
    for pattern, weight, label in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            max_risk = max(max_risk, weight)
            reasons.append(label)

    if max_risk >= 0.75:
        return GuardrailResult(
            allowed=False,
            risk_score=max_risk,
            reason="; ".join(reasons),
            sanitized_text="",
        )

    # Strip control characters while preserving normal punctuation
    sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    return GuardrailResult(
        allowed=True,
        risk_score=max_risk,
        reason="Passed prompt-injection check",
        sanitized_text=sanitized,
    )


def validate_tool_arguments(tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
    """Validate tool-call arguments against safe bounds before execution."""
    if tool_name == "set_target_speed":
        speed = args.get("speed_kmh")
        if not isinstance(speed, (int, float)) or speed < 0 or speed > 80:
            return False, f"Invalid speed_kmh={speed}; must be in [0, 80]."
    elif tool_name == "inject_hazard":
        lat, lng = args.get("lat"), args.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            return False, "Hazard coordinates (lat, lng) must be numeric."
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            return False, f"Hazard coordinates ({lat}, {lng}) out of WGS84 bounds."
    elif tool_name in ("compute_shortest_path", "compute_osrm_path"):
        if "vehicle_id" not in args:
            return False, "Missing required 'vehicle_id'."
    return True, "OK"


def detect_trajectory_hallucination(
    waypoints: list[tuple[float, float]],
    max_step_jump_m: float = 1200.0,
) -> tuple[bool, str]:
    """Verify proposed WGS84 (lat, lng) waypoints obey physical continuity & valid bounds."""
    if not waypoints:
        return False, "Hallucination check failed: empty waypoint list."
    import math

    for idx, (lat, lng) in enumerate(waypoints):
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            return False, f"Hallucination detected: waypoint {idx} ({lat:.4f}, {lng:.4f}) outside WGS84 bounds."
        if idx > 0:
            plat, plng = waypoints[idx - 1]
            # Approximate meters for fast guardrail check
            d_m = math.hypot((lat - plat) * 111320.0, (lng - plng) * 111320.0 * max(math.cos(math.radians(lat)), 0.1))
            if d_m > max_step_jump_m:
                return False, f"Hallucination detected: discontinuous jump of {d_m:.1f}m between waypoints {idx-1} and {idx}."
    return True, "Trajectory physically valid"
