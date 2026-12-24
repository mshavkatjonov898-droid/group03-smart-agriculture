"""Configuration for Group 3 — Smart Agriculture and Irrigation IoT Dashboard.

All connection parameters, credentials, and anomaly thresholds are loaded from
environment variables (or a local .env file, never committed to Git).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# --- Group 3 MQTT Topics and Simulated Devices ---

MQTT_TOPIC_PREFIX = os.getenv("MQTT_TOPIC_PREFIX", "group03/#")

ALLOWED_TOPICS: dict[str, str] = {
    "group03/agriculture/field01": "field01",
    "group03/agriculture/field02": "field02",
    "group03/agriculture/field03": "field03",
}

DEVICE_IDS: tuple[str, ...] = ("field01", "field02", "field03")

DEVICE_META: dict[str, dict[str, str]] = {
    "field01": {
        "name": "Field 01 — North Plot",
        "topic": "group03/agriculture/field01",
        "crop": "Wheat",
    },
    "field02": {
        "name": "Field 02 — Central Greenhouse",
        "topic": "group03/agriculture/field02",
        "crop": "Tomatoes",
    },
    "field03": {
        "name": "Field 03 — South Orchard",
        "topic": "group03/agriculture/field03",
        "crop": "Orchard",
    },
}

# --- Shared Metadata & 12 Telemetry Field Specifications (live mqtt.digi2t.uz schema) ---

METADATA_FIELDS: tuple[str, ...] = (
    "device_id",
    "timestamp",
    "run_id",
    "sequence",
    "synthetic",
)

TELEMETRY_SPECS: dict[str, dict[str, Any]] = {
    "soil_moisture_percent": {
        "label": "Soil Moisture",
        "type": "float",
        "unit": "%",
        "min": 0.0,
        "max": 100.0,
    },
    "air_temperature_c": {
        "label": "Air Temperature",
        "type": "float",
        "unit": "°C",
        "min": -30.0,
        "max": 65.0,
    },
    "humidity_percent": {
        "label": "Air Humidity",
        "type": "float",
        "unit": "%",
        "min": 0.0,
        "max": 100.0,
    },
    "soil_temperature_c": {
        "label": "Soil Temperature",
        "type": "float",
        "unit": "°C",
        "min": -20.0,
        "max": 70.0,
    },
    "soil_ph": {
        "label": "Soil pH",
        "type": "float",
        "unit": "pH",
        "min": 0.0,
        "max": 14.0,
    },
    "light_lux": {
        "label": "Light Intensity",
        "type": "float",
        "unit": "lux",
        "min": 0.0,
        "max": 200000.0,
    },
    "tank_level_percent": {
        "label": "Water Tank Level",
        "type": "float",
        "unit": "%",
        "min": 0.0,
        "max": 100.0,
    },
    "flow_l_min": {
        "label": "Water Flow Rate",
        "type": "float",
        "unit": "L/min",
        "min": 0.0,
        "max": 500.0,
    },
    "rainfall_mm_h": {
        "label": "Rainfall Rate",
        "type": "float",
        "unit": "mm/h",
        "min": 0.0,
        "max": 500.0,
    },
    "wind_speed_m_s": {
        "label": "Wind Speed",
        "type": "float",
        "unit": "m/s",
        "min": 0.0,
        "max": 100.0,
    },
    "irrigation_active": {
        "label": "Irrigation Active",
        "type": "bool",
        "unit": "",
    },
    "soil_ec_ms_cm": {
        "label": "Soil EC",
        "type": "float",
        "unit": "mS/cm",
        "min": 0.0,
        "max": 20.0,
    },
}

TELEMETRY_FIELDS: tuple[str, ...] = tuple(TELEMETRY_SPECS.keys())


@dataclass
class AppConfig:
    """Runtime application configuration loaded from environment variables."""

    # MQTT Broker settings (teacher-provided TLS broker: mqtt.digi2t.uz:8883, anonymous)
    mqtt_host: str = field(default_factory=lambda: os.getenv("MQTT_HOST", "mqtt.digi2t.uz"))
    mqtt_port: int = field(default_factory=lambda: int(os.getenv("MQTT_PORT", "8883")))
    mqtt_use_tls: bool = field(default_factory=lambda: _env_bool("MQTT_USE_TLS", True))
    mqtt_tls_insecure: bool = field(default_factory=lambda: _env_bool("MQTT_TLS_INSECURE", False))
    mqtt_username: str = field(default_factory=lambda: os.getenv("MQTT_USERNAME", ""))
    mqtt_password: str = field(default_factory=lambda: os.getenv("MQTT_PASSWORD", ""))
    mqtt_client_id: str = field(
        default_factory=lambda: os.getenv("MQTT_CLIENT_ID", "group03-smart-agriculture")
    )
    mqtt_keepalive: int = field(default_factory=lambda: int(os.getenv("MQTT_KEEPALIVE", "60")))
    mqtt_topic_prefix: str = field(
        default_factory=lambda: os.getenv("MQTT_TOPIC_PREFIX", MQTT_TOPIC_PREFIX)
    )
    mqtt_enabled: bool = field(default_factory=lambda: _env_bool("MQTT_ENABLED", True))

    # Database settings (MySQL for production/Docker, SQLite for isolated tests)
    db_backend: str = field(default_factory=lambda: os.getenv("DB_BACKEND", "mysql"))
    mysql_host: str = field(default_factory=lambda: os.getenv("MYSQL_HOST", "127.0.0.1"))
    mysql_port: int = field(default_factory=lambda: int(os.getenv("MYSQL_PORT", "3306")))
    mysql_user: str = field(default_factory=lambda: os.getenv("MYSQL_USER", "agri_user"))
    mysql_password: str = field(default_factory=lambda: os.getenv("MYSQL_PASSWORD", ""))
    mysql_database: str = field(
        default_factory=lambda: os.getenv("MYSQL_DATABASE", "smart_agriculture")
    )
    sqlite_path: str = field(default_factory=lambda: os.getenv("SQLITE_PATH", ":memory:"))

    # Group 3 Configurable Anomaly Thresholds
    dry_soil_threshold_pct: float = field(
        default_factory=lambda: float(os.getenv("DRY_SOIL_THRESHOLD_PCT", "30.0"))
    )
    low_tank_threshold_pct: float = field(
        default_factory=lambda: float(os.getenv("LOW_TANK_THRESHOLD_PCT", "20.0"))
    )
    soil_ph_min: float = field(default_factory=lambda: float(os.getenv("SOIL_PH_MIN", "5.5")))
    soil_ph_max: float = field(default_factory=lambda: float(os.getenv("SOIL_PH_MAX", "7.5")))

    # Flask & Dashboard settings
    flask_host: str = field(default_factory=lambda: os.getenv("FLASK_HOST", "0.0.0.0"))
    flask_port: int = field(default_factory=lambda: int(os.getenv("FLASK_PORT", "5000")))
    flask_debug: bool = field(default_factory=lambda: _env_bool("FLASK_DEBUG", False))
    stale_after_seconds: float = field(
        default_factory=lambda: float(os.getenv("STALE_AFTER_SECONDS", "15.0"))
    )
    history_limit: int = field(default_factory=lambda: int(os.getenv("HISTORY_LIMIT", "300")))
    default_chart_minutes: int = field(
        default_factory=lambda: int(os.getenv("DEFAULT_CHART_MINUTES", "60"))
    )

    @classmethod
    def from_env(cls) -> "AppConfig":
        return cls()


# Module-level defaults for convenient imports
DEFAULT_CONFIG = AppConfig.from_env()
MQTT_HOST = DEFAULT_CONFIG.mqtt_host
MQTT_PORT = DEFAULT_CONFIG.mqtt_port
MQTT_USE_TLS = DEFAULT_CONFIG.mqtt_use_tls
STALE_AFTER_SECONDS = DEFAULT_CONFIG.stale_after_seconds
DRY_SOIL_THRESHOLD_PCT = DEFAULT_CONFIG.dry_soil_threshold_pct
LOW_TANK_THRESHOLD_PCT = DEFAULT_CONFIG.low_tank_threshold_pct
SOIL_PH_MIN = DEFAULT_CONFIG.soil_ph_min
SOIL_PH_MAX = DEFAULT_CONFIG.soil_ph_max
