"""Core configuration for Autonomous Road Path-Planning Coordination Agent (SIH26037)."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Project Metadata
    app_name: str = "Autonomous Road Path-Planning Coordination Agent (SIH26037)"
    app_version: str = "1.0.0"
    group_id: str = "Group 23"

    # 3 External API Keys
    gemini_api_key: str = ""
    gemini_api_keys: str = ""
    groq_api_key: str = ""
    groq_api_keys: str = ""
    openweather_api_key: str = ""
    openweather_api_keys: str = ""

    # External Model & Weather Config
    gemini_model: str = "gemini-2.5-flash"
    groq_model: str = "openai/gpt-oss-120b"
    default_weather_city: str = "Bengaluru,IN"

    # Security & JWT
    jwt_secret_key: str = "sih26037-dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # Simulation & Safety Thresholds
    sim_tick_hz: int = 20
    min_ttc_seconds: float = 2.2
    max_speed_kmh: float = 80.0
    llm_timeout_seconds: float = 8.0

    def _parse_key_list(self, single: str, multi: str) -> list[str]:
        raw = multi.strip().strip("[]")
        keys = [k.strip().strip("\"'") for k in raw.split(",") if k.strip()] if raw else []
        if single and not single.startswith("your_"):
            keys.insert(0, single.strip())
        return [k for k in keys if k and not k.startswith("your_")]

    def get_gemini_keys(self) -> list[str]:
        """Return list of configured Gemini API keys."""
        return self._parse_key_list(self.gemini_api_key, self.gemini_api_keys)

    def get_groq_keys(self) -> list[str]:
        """Return list of configured Groq API keys."""
        return self._parse_key_list(self.groq_api_key, self.groq_api_keys)

    def get_openweather_keys(self) -> list[str]:
        """Return list of configured OpenWeatherMap API keys."""
        return self._parse_key_list(self.openweather_api_key, self.openweather_api_keys)

    def api_status(self) -> dict[str, bool]:
        """Return whether each of the 3 external API keys is configured (non-placeholder)."""
        return {
            "gemini": len(self.get_gemini_keys()) > 0,
            "groq": len(self.get_groq_keys()) > 0,
            "openweather": len(self.get_openweather_keys()) > 0,
        }


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
