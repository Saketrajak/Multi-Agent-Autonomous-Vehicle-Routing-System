"""Unified async clients for the 3 External APIs: Gemini, Groq, and OpenWeatherMap."""

import asyncio
import time
from typing import Any

import httpx

from app.config import get_settings
from app.observability.telemetry import get_telemetry


_gemini_key_idx = 0
_key_cooldowns: dict[str, float] = {}
_weather_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _is_in_cooldown(key: str) -> bool:
    return time.monotonic() < _key_cooldowns.get(key, 0.0)


def _mark_cooldown(key: str, seconds: float = 60.0) -> None:
    _key_cooldowns[key] = time.monotonic() + seconds


async def call_gemini(prompt: str, system_instruction: str = "") -> tuple[str, str]:
    """Call Google Gemini API with automatic key rotation across GEMINI_API_KEYS."""
    global _gemini_key_idx
    settings = get_settings()
    telemetry = get_telemetry()
    keys = settings.get_gemini_keys()

    if not keys:
        return "", "unconfigured"

    from google import genai
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=system_instruction or None,
        temperature=0.2,
        max_output_tokens=350,
    )

    for attempt in range(min(len(keys), 6)):
        idx = (_gemini_key_idx + attempt) % len(keys)
        api_key = keys[idx]
        if _is_in_cooldown(api_key):
            continue
        try:
            client = genai.Client(api_key=api_key)

            def _sync_call() -> str:
                resp = client.models.generate_content(
                    model=settings.gemini_model,
                    contents=prompt,
                    config=config,
                )
                return (resp.text or "").strip()

            text = await asyncio.wait_for(asyncio.to_thread(_sync_call), timeout=settings.llm_timeout_seconds)
            if text:
                _gemini_key_idx = (idx + 1) % len(keys)
                telemetry.api_calls["gemini"] += 1
                return text, "gemini"
        except Exception:
            _mark_cooldown(api_key)
            continue

    return "", "failed"


_groq_key_idx = 0


async def call_groq(prompt: str, system_instruction: str = "") -> tuple[str, str]:
    """Call Groq API with automatic key rotation across GROQ_API_KEYS."""
    global _groq_key_idx
    settings = get_settings()
    telemetry = get_telemetry()
    keys = settings.get_groq_keys()

    if not keys:
        return "", "unconfigured"

    from groq import AsyncGroq

    messages = []
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})
    messages.append({"role": "user", "content": prompt})

    for attempt in range(min(len(keys), 5)):
        idx = (_groq_key_idx + attempt) % len(keys)
        api_key = keys[idx]
        if _is_in_cooldown(api_key):
            continue
        try:
            client = AsyncGroq(api_key=api_key, timeout=settings.llm_timeout_seconds)
            resp = await client.chat.completions.create(
                model=settings.groq_model,
                messages=messages,
                temperature=0.1,
                max_tokens=300,
            )
            text = (resp.choices[0].message.content or "").strip()
            if text:
                _groq_key_idx = (idx + 1) % len(keys)
                telemetry.api_calls["groq"] += 1
                return text, "groq"
        except Exception:
            _mark_cooldown(api_key)
            continue

    return "", "failed"


async def call_gemini_with_groq_failover(prompt: str, system_instruction: str = "") -> tuple[str, str]:
    """Try Gemini first; on failure/timeout, automatically fail over to Groq."""
    telemetry = get_telemetry()
    text, provider = await call_gemini(prompt, system_instruction)
    if text:
        return text, provider

    text, provider = await call_groq(prompt, system_instruction)
    if text:
        telemetry.llm_fallbacks += 1
        return text, "groq_failover"

    telemetry.api_calls["fallback"] += 1
    return "", "deterministic_fallback"


_owm_key_idx = 0


async def fetch_live_weather(city: str | None = None) -> dict[str, Any]:
    """Fetch live weather from OpenWeatherMap with automatic key rotation and synthetic fallback."""
    global _owm_key_idx
    settings = get_settings()
    telemetry = get_telemetry()
    target_city = city or settings.default_weather_city
    cache_key = target_city.strip().lower()
    cached = _weather_cache.get(cache_key)
    if cached and time.monotonic() < cached[0]:
        return cached[1]
    keys = settings.get_openweather_keys()

    if not keys:
        return {
            "condition": "Clear",
            "visibility_m": 10000.0,
            "rain_mm": 0.0,
            "temp_c": 26.0,
            "city": target_city,
            "source": "synthetic_fallback",
        }

    url = "https://api.openweathermap.org/data/2.5/weather"
    async with httpx.AsyncClient(timeout=5.0) as client:
        for attempt in range(min(len(keys), 4)):
            idx = (_owm_key_idx + attempt) % len(keys)
            api_key = keys[idx]
            try:
                resp = await client.get(url, params={"q": target_city, "appid": api_key, "units": "metric"})
                resp.raise_for_status()
                data = resp.json()
                _owm_key_idx = (idx + 1) % len(keys)
                telemetry.api_calls["openweather"] += 1
                weather_main = data.get("weather", [{}])[0].get("main", "Clear")
                visibility = float(data.get("visibility", 10000.0))
                rain_mm = float(data.get("rain", {}).get("1h", 0.0))
                temp_c = float(data.get("main", {}).get("temp", 25.0))
                res = {
                    "condition": weather_main,
                    "visibility_m": visibility,
                    "rain_mm": rain_mm,
                    "temp_c": temp_c,
                    "city": target_city,
                    "source": "openweather_live",
                }
                _weather_cache[cache_key] = (time.monotonic() + 300.0, res)
                return res
            except Exception:
                continue

    return {
        "condition": "Clear",
        "visibility_m": 10000.0,
        "rain_mm": 0.0,
        "temp_c": 26.0,
        "city": target_city,
        "source": "synthetic_fallback",
    }
