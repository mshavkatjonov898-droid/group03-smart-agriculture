"""Shared offline Pytest fixtures for Group 3 Smart Agriculture tests.

No live MQTT broker or external MySQL server is required: tests use an isolated
temporary SQLite database and a FakeMQTTClient test double.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app import create_app
from app.analytics import AgricultureAnalytics
from app.config import AppConfig
from app.database import DatabaseManager
from app.mqtt_client import MQTTService

SAMPLES_PATH = Path(__file__).parent / "sample_payloads.json"


class FakeMQTTClient:
    """In-memory test double mimicking paho-mqtt 2.x Client methods."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.on_connect = None
        self.on_disconnect = None
        self.on_message = None
        self.connected_to: tuple[str, int, int] | None = None
        self.subscriptions: list[tuple[str, int]] = []
        self.loop_running = False
        self.credentials: tuple[str, str] | None = None
        self.tls_configured = False
        self.tls_kwargs: dict[str, Any] = {}

    def tls_set(self, *args: Any, **kwargs: Any) -> None:
        self.tls_configured = True
        self.tls_kwargs = dict(kwargs)

    def tls_insecure_set(self, value: bool) -> None:
        self.tls_insecure = value

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.credentials = (username, password or "")

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        self.reconnect_delay = (min_delay, max_delay)

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        self.connected_to = (host, port, keepalive)

    def connect(self, host: str, port: int = 1883, keepalive: int = 60) -> int:
        self.connected_to = (host, port, keepalive)
        return 0

    def subscribe(self, topic: str, qos: int = 0) -> tuple[int, int]:
        self.subscriptions.append((topic, qos))
        return (0, 1)

    def loop_start(self) -> None:
        self.loop_running = True

    def loop_stop(self) -> None:
        self.loop_running = False

    def disconnect(self) -> int:
        self.loop_running = False
        return 0


@pytest.fixture(scope="session")
def sample_payloads() -> dict[str, dict[str, Any]]:
    return json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))


@pytest.fixture()
def test_config(tmp_path: Path) -> AppConfig:
    return AppConfig(
        mqtt_host="mqtt.digi2t.uz",
        mqtt_port=8883,
        mqtt_use_tls=True,
        mqtt_topic_prefix="group03/#",
        mqtt_enabled=False,
        db_backend="sqlite",
        sqlite_path=str(tmp_path / "test_smart_agriculture.db"),
        dry_soil_threshold_pct=30.0,
        low_tank_threshold_pct=20.0,
        soil_ph_min=5.5,
        soil_ph_max=7.5,
        stale_after_seconds=15.0,
    )


@pytest.fixture()
def db_manager(test_config: AppConfig) -> DatabaseManager:
    db = DatabaseManager(config=test_config)
    db.initialize()
    yield db
    db.close()


@pytest.fixture()
def analytics_engine(test_config: AppConfig) -> AgricultureAnalytics:
    return AgricultureAnalytics(config=test_config)


@pytest.fixture()
def mqtt_service(
    test_config: AppConfig,
    db_manager: DatabaseManager,
    analytics_engine: AgricultureAnalytics,
) -> MQTTService:
    return MQTTService(
        config=test_config,
        db=db_manager,
        analytics=analytics_engine,
        client_factory=FakeMQTTClient,
    )


@pytest.fixture()
def flask_app(
    test_config: AppConfig,
    db_manager: DatabaseManager,
    mqtt_service: MQTTService,
    analytics_engine: AgricultureAnalytics,
):
    app = create_app(
        config=test_config,
        db=db_manager,
        mqtt_service=mqtt_service,
        analytics=analytics_engine,
        start_mqtt=False,
    )
    app.config["TESTING"] = True
    return app


@pytest.fixture()
def client(flask_app):
    return flask_app.test_client()
