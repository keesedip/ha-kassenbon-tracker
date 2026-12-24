"""Configuration loader for Home Assistant Add-on options and environment variables."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _parse_csv(value: str) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


@dataclass
class AppConfig:
    # Storage paths
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("DATA_DIR", "/data")))
    watch_folder: str = "/share/kassenbons"

    # Scheduling
    schedule_mode: str = "daily"  # daily | weekly | interval_hours | manual
    schedule_time: str = "06:30"
    schedule_weekday: str = "sun"  # mon..sun
    schedule_interval_hours: int = 24

    # IMAP email ingestion
    imap_enabled: bool = False
    imap_host: str = ""
    imap_port: int = 993
    imap_use_ssl: bool = True
    imap_username: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    imap_subject_filter: str = "eBon,Kassenbon,Beleg,Quittung,Rechnung,Receipt"
    imap_sender_filter: str = ""
    imap_processed_folder: str = ""
    imap_lookback_days: int = 90

    # Parsing & hybrid AI
    ocr_enabled: bool = True
    ai_provider: str = "none"  # none | gemini | openai | ollama
    ai_mode: str = "fallback"  # fallback | always
    ai_api_key: str = ""
    ai_model: str = "gemini-2.5-flash"
    ai_base_url: str = "http://localhost:11434"

    # Home Assistant integration
    ha_sensors_enabled: bool = True
    ha_base_url: str = ""
    ha_token: str = ""
    currency: str = "EUR"
    log_level: str = "info"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "kassenbon_tracker.db"

    @property
    def pdf_dir(self) -> Path:
        return self.data_dir / "pdfs"

    @property
    def subject_keywords(self) -> list[str]:
        return _parse_csv(self.imap_subject_filter)

    @property
    def sender_keywords(self) -> list[str]:
        return _parse_csv(self.imap_sender_filter)

    @property
    def supervisor_token(self) -> str:
        for env_key in ("SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
            val = os.environ.get(env_key, "").strip()
            if val:
                return val
        for s6_path in (
            Path("/run/s6/container_environment/SUPERVISOR_TOKEN"),
            Path("/run/s6/container_environment/HASSIO_TOKEN"),
        ):
            try:
                if s6_path.is_file():
                    val = s6_path.read_text(encoding="utf-8").strip()
                    if val:
                        return val
            except OSError:
                pass
        return ""

    @property
    def effective_ha_url(self) -> str:
        if self.ha_base_url:
            return self.ha_base_url.rstrip("/")
        if self.supervisor_token:
            return "http://supervisor/core/api"
        return ""

    @property
    def effective_ha_token(self) -> str:
        return self.ha_token or self.supervisor_token

    def to_public_dict(self) -> dict[str, Any]:
        """Return safe configuration dictionary without exposing passwords/keys."""
        return {
            "schedule_mode": self.schedule_mode,
            "schedule_time": self.schedule_time,
            "schedule_weekday": self.schedule_weekday,
            "schedule_interval_hours": self.schedule_interval_hours,
            "imap_enabled": self.imap_enabled,
            "imap_host": self.imap_host,
            "imap_port": self.imap_port,
            "imap_use_ssl": self.imap_use_ssl,
            "imap_username": self.imap_username,
            "imap_password_set": bool(self.imap_password),
            "imap_folder": self.imap_folder,
            "imap_subject_filter": self.imap_subject_filter,
            "imap_sender_filter": self.imap_sender_filter,
            "imap_processed_folder": self.imap_processed_folder,
            "imap_lookback_days": self.imap_lookback_days,
            "watch_folder": self.watch_folder,
            "ocr_enabled": self.ocr_enabled,
            "ai_provider": self.ai_provider,
            "ai_mode": self.ai_mode,
            "ai_api_key_set": bool(self.ai_api_key),
            "ai_model": self.ai_model,
            "ai_base_url": self.ai_base_url,
            "ha_sensors_enabled": self.ha_sensors_enabled,
            "ha_connected_mode": "supervisor"
            if self.supervisor_token
            else ("external" if (self.ha_base_url and self.ha_token) else "standalone"),
            "currency": self.currency,
            "log_level": self.log_level,
        }


def load_config(options_path: Path | None = None) -> AppConfig:
    """Load configuration from Home Assistant /data/options.json and env overrides."""
    data_dir = Path(os.environ.get("DATA_DIR", "/data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "pdfs").mkdir(parents=True, exist_ok=True)

    cfg = AppConfig(data_dir=data_dir)
    opt_file = options_path or (data_dir / "options.json")

    raw: dict[str, Any] = {}
    if opt_file.exists():
        try:
            raw = json.loads(opt_file.read_text(encoding="utf-8"))
        except Exception:
            raw = {}

    # Apply options.json values
    for key, value in raw.items():
        if hasattr(cfg, key) and value is not None:
            setattr(cfg, key, value)

    # Apply optional environment variable overrides (handy for Docker Compose / testing)
    env_map: dict[str, tuple[str, type]] = {
        "KT_WATCH_FOLDER": ("watch_folder", str),
        "KT_SCHEDULE_MODE": ("schedule_mode", str),
        "KT_SCHEDULE_TIME": ("schedule_time", str),
        "KT_SCHEDULE_WEEKDAY": ("schedule_weekday", str),
        "KT_SCHEDULE_INTERVAL_HOURS": ("schedule_interval_hours", int),
        "KT_IMAP_ENABLED": ("imap_enabled", bool),
        "KT_IMAP_HOST": ("imap_host", str),
        "KT_IMAP_PORT": ("imap_port", int),
        "KT_IMAP_USE_SSL": ("imap_use_ssl", bool),
        "KT_IMAP_USERNAME": ("imap_username", str),
        "KT_IMAP_PASSWORD": ("imap_password", str),
        "KT_IMAP_FOLDER": ("imap_folder", str),
        "KT_IMAP_SUBJECT_FILTER": ("imap_subject_filter", str),
        "KT_IMAP_SENDER_FILTER": ("imap_sender_filter", str),
        "KT_IMAP_PROCESSED_FOLDER": ("imap_processed_folder", str),
        "KT_IMAP_LOOKBACK_DAYS": ("imap_lookback_days", int),
        "KT_OCR_ENABLED": ("ocr_enabled", bool),
        "KT_AI_PROVIDER": ("ai_provider", str),
        "KT_AI_MODE": ("ai_mode", str),
        "KT_AI_API_KEY": ("ai_api_key", str),
        "KT_AI_MODEL": ("ai_model", str),
        "KT_AI_BASE_URL": ("ai_base_url", str),
        "KT_HA_SENSORS_ENABLED": ("ha_sensors_enabled", bool),
        "KT_HA_BASE_URL": ("ha_base_url", str),
        "KT_HA_TOKEN": ("ha_token", str),
        "KT_CURRENCY": ("currency", str),
        "KT_LOG_LEVEL": ("log_level", str),
    }

    for env_key, (attr, cast_type) in env_map.items():
        env_val = os.environ.get(env_key)
        if env_val is None or env_val == "":
            continue
        if cast_type is bool:
            setattr(cfg, attr, env_val.lower() in {"1", "true", "yes", "on"})
        elif cast_type is int:
            try:
                setattr(cfg, attr, int(env_val))
            except ValueError:
                pass
        else:
            setattr(cfg, attr, env_val)

    return cfg
