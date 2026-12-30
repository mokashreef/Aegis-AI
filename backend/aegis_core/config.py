"""
Aegis AI - Application Configuration & Environment Management.
Adheres strictly to the Zero API Keys Assumption while providing flexible local configuration.
"""

import os
import sys
from pathlib import Path
from typing import List
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Project Root Resolution
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


def _default_storage_dir() -> Path:
    """Writable per-user storage on every OS.

    Source checkouts keep the historical ``<repo>/storage`` layout. A frozen
    sidecar (PyInstaller, shipped inside the Tauri bundle) must never write
    into the install directory, so it uses the platform data directory.
    ``AEGIS_STORAGE_DIR`` always wins (the Tauri shell passes its app-data dir).
    """
    override = os.environ.get("AEGIS_STORAGE_DIR")
    if override:
        return Path(override).expanduser()
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
            return base / "AegisAI"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "AegisAI"
        xdg = os.environ.get("XDG_DATA_HOME")
        return (Path(xdg) if xdg else Path.home() / ".local" / "share") / "aegis-ai"
    return PROJECT_ROOT / "storage"


def _sanitize_no_proxy_env() -> None:
    """Drop IPv6 entries from NO_PROXY/no_proxy before httpx reads them.

    httpx (<=0.29) raises ``InvalidURL: Invalid port: ':1]'`` while parsing
    NO_PROXY values that contain IPv6 literals such as ``::1`` or
    ``[fd00::1]`` -- a shape corporate/VPN setups commonly export. That crash
    took down every cloud-fallback request. IPv6 no-proxy entries only matter
    for direct IPv6 destinations, which this local-first app does not use, so
    removing them keeps the user's proxy working instead of failing hard.
    """
    for key in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(key)
        if not raw or ":" not in raw:
            continue
        kept = []
        for part in raw.split(","):
            entry = part.strip()
            if not entry:
                continue
            # A single colon followed by a numeric port is a legal
            # host:port entry (``localhost:8080``, ``.example.com:443``)
            # that httpx parses fine; only IPv6 literals (bracketed or
            # with several colons) crash it, so keep the former.
            host, sep, port = entry.rpartition(":")
            if sep and host and ":" not in host and not host.startswith("[") and port.isdigit():
                kept.append(entry)
            elif ":" not in entry:
                kept.append(entry)
        os.environ[key] = ",".join(kept)


_sanitize_no_proxy_env()

STORAGE_DIR = _default_storage_dir()
LOGS_DIR = STORAGE_DIR / "logs"


class Settings(BaseSettings):
    """Core settings configuration loaded from environment variables and defaults."""

    model_config = SettingsConfigDict(
        env_prefix="AEGIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core Application Metadata
    app_name: str = Field(default="Aegis AI", description="Application display name")
    app_version: str = Field(default="2.3.0", description="Semantic version string")
    debug: bool = Field(default=False, description="Debug mode toggle for verbose telemetry")
    environment: str = Field(default="development", description="Environment: development, test, production")

    # Networking & Gateway
    host: str = Field(default="127.0.0.1", description="Binding address (strictly local by default)")
    port: int = Field(default=8420, ge=1, le=65535, description="Daemon HTTP & WebSocket listener port")
    cors_origins: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8420",
            "http://127.0.0.1:8420",
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ],
        description="Allowed CORS origins for the frontend HUD and desktop wrapper",
    )

    # Storage & Persistence
    base_dir: Path = Field(default=PROJECT_ROOT, description="Application root directory")
    storage_dir: Path = Field(default=STORAGE_DIR, description="Root directory for local storage")
    db_path: Path = Field(default=STORAGE_DIR / "aegis.db", description="Path to primary SQLite database")
    logs_dir: Path = Field(default=LOGS_DIR, description="Directory for rolling log files")

    # AI Runtime & Inference Engine (Zero API Key Priority)
    ollama_host: str = Field(default="http://localhost:11434", description="Local Ollama instance endpoint")
    default_model: str = Field(default="llama3.2:latest", description="Primary model identifier for local inference")
    fallback_model: str = Field(default="mistral", description="Secondary fallback model")
    request_timeout_seconds: float = Field(default=25.0, gt=0, description="Maximum wait time for inference streaming")
    enable_cloud_fallback: bool = Field(
        default=True,
        description="Enable free, zero-key anonymous fallback endpoints (Pollinations) if Ollama is unreachable",
    )
    first_token_timeout_seconds: float = Field(
        default=30.0, gt=0,
        description="Max wait for the first streamed token before an honest Arabic timeout error (AEGIS_FIRST_TOKEN_TIMEOUT_SECONDS)",
    )
    # Optional BYOK OpenAI-compatible provider (never required, no key by default).
    # Env: AEGIS_OPENAI_COMPATIBLE_BASE_URL / _API_KEY / _MODEL
    # (plain OPENAI_BASE_URL / OPENAI_API_KEY / OPENAI_MODEL also honoured).
    openai_compatible_base_url: str = Field(
        default="",
        description="Optional OpenAI-compatible base URL, e.g. https://api.example.com/v1 or http://localhost:1234/v1",
    )
    openai_compatible_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="Optional BYOK API key for the OpenAI-compatible provider; empty for keyless local servers",
    )
    openai_compatible_model: str = Field(
        default="",
        description="Model id for the optional OpenAI-compatible provider",
    )

    # Desktop Automation & Safety
    require_confirmation_for_destructive: bool = Field(
        default=True,
        description="Always pause and request confirmation before deleting files or killing external processes",
    )
    allowed_apps: List[str] = Field(
        default_factory=lambda: [
            "notepad.exe",
            "calc.exe",
            "explorer.exe",
            "cmd.exe",
            "powershell.exe",
            "code.cmd",
            "mspaint.exe",
        ],
        description="Whitelisted application executables for safe launching",
    )

    # Voice Pipeline
    voice_enabled: bool = Field(default=True, description="Enable voice synthesis and transcription interfaces")
    whisper_model_size: str = Field(
        default="base",
        description=(
            "Faster-Whisper model size: base (~145MB, default, better Arabic) "
            "or tiny (~75MB, faster/weaker Arabic) / small. Downloads once in "
            "the background; user choice in settings overrides this."
        ),
    )
    piper_voice: str = Field(default="en_US-lessac-medium", description="Piper neural TTS voice identifier")
    wake_word_enabled: bool = Field(
        default=False,
        description="Opt-in wake word (English openWakeWord models only, e.g. hey_jarvis; no free Arabic model). Push-to-talk is the default.",
    )
    wake_word_model: str = Field(default="hey_jarvis", description="Acoustic keyword model name")
    wake_word_threshold: float = Field(default=0.55, ge=0.0, le=1.0, description="Confidence threshold [0.0 - 1.0]")

    @model_validator(mode="after")
    def _derive_storage_paths(self):
        # db_path/logs_dir defaults come from the module-global
        # STORAGE_DIR; if storage_dir itself was customised (.env or
        # constructor) they must follow it, or data splits silently
        # across two folders. Explicit values always win.
        if "db_path" not in self.model_fields_set:
            self.db_path = self.storage_dir / "aegis.db"
        if "logs_dir" not in self.model_fields_set:
            self.logs_dir = self.storage_dir / "logs"
        return self

    def ensure_directories(self) -> None:
        """Create necessary persistent storage and log directories."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


# Global singleton instance
settings = Settings()
settings.ensure_directories()
