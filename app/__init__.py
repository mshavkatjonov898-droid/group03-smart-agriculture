"""Flask application factory for Group 3 — Smart Agriculture and Irrigation."""

from __future__ import annotations

from typing import Any

from flask import Flask

from app.analytics import AgricultureAnalytics
from app.charts import ChartGenerator
from app.config import AppConfig
from app.database import DatabaseManager
from app.mqtt_client import MQTTService
from app.routes import register_routes


def create_app(
    config: AppConfig | None = None,
    db: Any | None = None,
    mqtt_service: Any | None = None,
    analytics: Any | None = None,
    start_mqtt: bool = False,
) -> Flask:
    """Create and configure the Flask IoT dashboard application."""
    cfg = config or AppConfig.from_env()

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    db_manager = db if db is not None else DatabaseManager(config=cfg)
    if db is None:
        db_manager.initialize()

    analytics_engine = analytics if analytics is not None else AgricultureAnalytics(config=cfg)
    chart_generator = ChartGenerator(config=cfg)
    mqtt_svc = (
        mqtt_service
        if mqtt_service is not None
        else MQTTService(config=cfg, db=db_manager, analytics=analytics_engine)
    )

    app.extensions["config"] = cfg
    app.extensions["db"] = db_manager
    app.extensions["analytics"] = analytics_engine
    app.extensions["charts"] = chart_generator
    app.extensions["mqtt_service"] = mqtt_svc

    register_routes(app)

    if start_mqtt and cfg.mqtt_enabled:
        mqtt_svc.start()

    return app
