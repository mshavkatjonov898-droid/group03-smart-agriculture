"""Application entry point for Group 3 — Smart Agriculture and Irrigation."""

from __future__ import annotations

import atexit
import logging

from app import create_app
from app.config import AppConfig

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def main() -> None:
    cfg = AppConfig.from_env()
    flask_app = create_app(config=cfg, start_mqtt=cfg.mqtt_enabled)

    mqtt_service = flask_app.extensions.get("mqtt_service")
    if mqtt_service is not None:
        atexit.register(mqtt_service.stop)

    flask_app.run(
        host=cfg.flask_host,
        port=cfg.flask_port,
        debug=cfg.flask_debug,
        use_reloader=False,
    )


if __name__ == "__main__":
    main()
