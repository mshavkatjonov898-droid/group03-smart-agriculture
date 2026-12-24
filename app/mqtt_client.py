"""Thread-safe Paho MQTT 2.x client service with TLS support for Group 3 (group03/#)."""

from __future__ import annotations

import logging
import ssl
import threading
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

import paho.mqtt.client as mqtt

from app.config import ALLOWED_TOPICS, AppConfig, DEVICE_IDS
from app.models import (
    FieldState,
    PayloadValidationError,
    TelemetryReading,
    create_initial_field_states,
    extract_device_id,
    parse_telemetry_payload,
)

logger = logging.getLogger(__name__)


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_dt.isoformat().replace("+00:00", "Z")


class MQTTService:
    """Manages MQTT subscription to `group03/#`, TLS encryption, device routing,
    thread-safe state, auto-reconnection, database persistence, and alert evaluation.
    """

    def __init__(
        self,
        config: AppConfig | None = None,
        db: Any | None = None,
        analytics: Any | None = None,
        client_factory: Any | None = None,
    ) -> None:
        self.config = config or AppConfig.from_env()
        self.db = db
        self.analytics = analytics
        self._client_factory = client_factory

        self._lock = threading.RLock()
        self._client: Any | None = None
        self._stopping = False
        self._has_connected_once = False

        self._status = "disabled" if not self.config.mqtt_enabled else "disconnected"
        self._connected = False
        self._reconnect_count = 0
        self._messages_received = 0
        self._messages_valid = 0
        self._messages_invalid = 0
        self._messages_unsupported = 0
        self._messages_duplicate = 0
        self._last_error: str | None = None
        self._last_message_at: datetime | None = None
        self._recent_errors: deque[dict[str, Any]] = deque(maxlen=20)
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=200)

        self._fields: dict[str, FieldState] = create_initial_field_states()
        self._history: dict[str, deque[TelemetryReading]] = {
            device_id: deque(maxlen=self.config.history_limit) for device_id in DEVICE_IDS
        }
        self._seen_keys_order: deque[tuple[str, str, int]] = deque(maxlen=5000)
        self._seen_keys_set: set[tuple[str, str, int]] = set()

        self._hydrate_from_db()

    def _hydrate_from_db(self) -> None:
        if self.db is None:
            return
        try:
            latest_map = self.db.get_latest_readings()
            with self._lock:
                for device_id, reading in latest_map.items():
                    if device_id in self._fields:
                        state = self._fields[device_id]
                        state.latest = reading
                        state.last_received_at = reading.received_at or reading.timestamp
                        if self.analytics is not None:
                            state.active_alerts = [
                                a.to_dict() for a in self.analytics.evaluate_alerts(reading)
                            ]
        except Exception as exc:
            logger.warning("Could not hydrate initial field state from DB: %s", exc)

    def _build_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory()
        return mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.config.mqtt_client_id,
            protocol=mqtt.MQTTv311,
        )

    def _on_connect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        is_failure = bool(getattr(reason_code, "is_failure", reason_code != 0))
        with self._lock:
            if not is_failure:
                if self._has_connected_once:
                    self._reconnect_count += 1
                self._has_connected_once = True
                self._connected = True
                self._status = "connected"
                self._last_error = None
            else:
                self._connected = False
                self._status = "connection_refused"
                self._last_error = f"MQTT connection refused: {reason_code}"
                self._record_error_locked(self._last_error)
                return

        try:
            client.subscribe(self.config.mqtt_topic_prefix, qos=0)
            logger.info("Subscribed to MQTT topic prefix %s", self.config.mqtt_topic_prefix)
        except Exception as exc:
            with self._lock:
                self._last_error = f"Subscribe failed: {exc}"
                self._record_error_locked(self._last_error)

    def _on_disconnect(
        self,
        client: Any,
        userdata: Any,
        disconnect_flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        with self._lock:
            self._connected = False
            if self._stopping:
                self._status = "stopped"
            else:
                self._status = "reconnecting"
                if reason_code not in (0, None):
                    self._last_error = f"Disconnected from broker: {reason_code}"

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        try:
            self.handle_message(message.topic, message.payload)
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.exception("Unhandled error in MQTT on_message: %s", exc)

    def _record_error_locked(self, message: str, topic: str | None = None) -> None:
        self._recent_errors.appendleft(
            {
                "timestamp": _iso_utc(datetime.now(timezone.utc)),
                "topic": topic,
                "error": message,
            }
        )

    def _track_dedup_key_locked(self, key: tuple[str, str, int]) -> bool:
        """Track (topic, run_id, sequence) in memory. Return False if already seen."""
        if key in self._seen_keys_set:
            return False
        if len(self._seen_keys_order) == self._seen_keys_order.maxlen:
            evicted = self._seen_keys_order.popleft()
            self._seen_keys_set.discard(evicted)
        self._seen_keys_order.append(key)
        self._seen_keys_set.add(key)
        return True

    def start(self) -> None:
        """Connect asynchronously (with TLS when enabled) and start the background loop."""
        with self._lock:
            if not self.config.mqtt_enabled:
                self._status = "disabled"
                self._connected = False
                return
            if self._client is not None:
                return
            self._stopping = False
            client = self._build_client()
            if self.config.mqtt_use_tls and hasattr(client, "tls_set"):
                cert_reqs = (
                    ssl.CERT_NONE if self.config.mqtt_tls_insecure else ssl.CERT_REQUIRED
                )
                client.tls_set(cert_reqs=cert_reqs, tls_version=ssl.PROTOCOL_TLS_CLIENT)
                if self.config.mqtt_tls_insecure and hasattr(client, "tls_insecure_set"):
                    client.tls_insecure_set(True)
            if self.config.mqtt_username:
                client.username_pw_set(self.config.mqtt_username, self.config.mqtt_password)
            client.on_connect = self._on_connect
            client.on_disconnect = self._on_disconnect
            client.on_message = self._on_message
            client.reconnect_delay_set(min_delay=1, max_delay=30)
            self._client = client
            self._status = "connecting"

        try:
            client.connect_async(
                self.config.mqtt_host,
                self.config.mqtt_port,
                keepalive=self.config.mqtt_keepalive,
            )
            client.loop_start()
        except Exception as exc:
            with self._lock:
                self._status = "reconnecting"
                self._connected = False
                self._last_error = f"MQTT start error: {exc}"
                self._record_error_locked(self._last_error)

    def stop(self) -> None:
        """Stop background loop and disconnect gracefully."""
        with self._lock:
            self._stopping = True
            client = self._client
            self._client = None
            self._connected = False
            self._status = "stopped"

        if client is not None:
            try:
                client.loop_stop()
            except Exception:
                pass
            try:
                client.disconnect()
            except Exception:
                pass

    def handle_message(self, topic: str, payload: bytes | str) -> dict[str, Any]:
        """Process one incoming MQTT message without ever raising exceptions."""
        try:
            with self._lock:
                self._messages_received += 1

            device_id = extract_device_id(topic)
            if device_id is None:
                with self._lock:
                    self._messages_unsupported += 1
                return {"status": "unsupported", "topic": topic}

            try:
                reading = parse_telemetry_payload(topic, payload)
            except PayloadValidationError as exc:
                with self._lock:
                    self._messages_invalid += 1
                    self._last_error = str(exc)
                    self._record_error_locked(str(exc), topic=topic)
                return {"status": "invalid", "topic": topic, "error": str(exc)}

            dedup_key = (reading.topic, reading.run_id, reading.sequence)
            inserted = True
            if self.db is not None:
                inserted = self.db.save_reading(reading)
            if inserted:
                with self._lock:
                    if not self._track_dedup_key_locked(dedup_key):
                        inserted = False

            if not inserted:
                with self._lock:
                    self._messages_duplicate += 1
                return {"status": "duplicate", "device_id": reading.device_id}

            alert_dicts: list[dict[str, Any]] = []
            if self.analytics is not None:
                alerts = self.analytics.evaluate_alerts(reading)
                alert_dicts = [a.to_dict() for a in alerts]
                for alert_dict in alert_dicts:
                    if self.db is not None:
                        self.db.save_event(alert_dict)
                    with self._lock:
                        self._recent_events.appendleft(dict(alert_dict))

            now_utc = reading.received_at or datetime.now(timezone.utc)
            with self._lock:
                state = self._fields[device_id]
                state.latest = reading
                state.last_received_at = now_utc
                state.reading_count += 1
                state.active_alerts = [dict(a) for a in alert_dicts]
                self._history[device_id].append(reading)
                self._messages_valid += 1
                self._last_message_at = now_utc

            return {
                "status": "ok",
                "device_id": reading.device_id,
                "alerts": alert_dicts,
            }
        except Exception as exc:  # pragma: no cover - defensive guarantee
            with self._lock:
                self._messages_invalid += 1
                self._last_error = str(exc)
                self._record_error_locked(str(exc), topic=topic)
            return {"status": "invalid", "topic": topic, "error": str(exc)}

    def get_status(self) -> dict[str, Any]:
        """Return thread-safe snapshot of MQTT connection state, broker info, counters, and recent errors."""
        with self._lock:
            return {
                "status": self._status,
                "connected": self._connected,
                "broker_host": self.config.mqtt_host,
                "broker_port": self.config.mqtt_port,
                "use_tls": self.config.mqtt_use_tls,
                "topic_prefix": self.config.mqtt_topic_prefix,
                "device_topics": list(ALLOWED_TOPICS.keys()),
                "reconnect_count": self._reconnect_count,
                "messages_received": self._messages_received,
                "messages_valid": self._messages_valid,
                "messages_invalid": self._messages_invalid,
                "messages_unsupported": self._messages_unsupported,
                "messages_duplicate": self._messages_duplicate,
                "last_message_at": _iso_utc(self._last_message_at),
                "last_error": self._last_error,
                "recent_errors": [dict(e) for e in self._recent_errors],
            }

    def get_fields_snapshot(self) -> dict[str, dict[str, Any]]:
        """Return thread-safe snapshot of all 3 fields (`field01`, `field02`, `field03`)."""
        now_utc = datetime.now(timezone.utc)
        with self._lock:
            return {
                device_id: self._fields[device_id].to_api_dict(
                    now=now_utc,
                    stale_after_seconds=self.config.stale_after_seconds,
                )
                for device_id in DEVICE_IDS
            }

    def get_latest_readings(self) -> dict[str, TelemetryReading]:
        """Return thread-safe mapping of latest TelemetryReading per reporting device."""
        with self._lock:
            return {
                device_id: state.latest
                for device_id, state in self._fields.items()
                if state.latest is not None
            }

    def get_history_by_device(
        self,
        device_filter: str = "all",
        minutes: int | None = None,
        limit: int = 500,
    ) -> dict[str, list[TelemetryReading]]:
        """Return chronological readings per device from database (or in-memory fallback)."""
        target_devices = DEVICE_IDS if device_filter == "all" else (device_filter,)
        since = (
            datetime.now(timezone.utc) - timedelta(minutes=minutes)
            if minutes is not None and minutes > 0
            else None
        )

        result: dict[str, list[TelemetryReading]] = {}
        for device_id in target_devices:
            if device_id not in self._history:
                continue
            readings: list[TelemetryReading] = []
            if self.db is not None:
                readings = self.db.get_readings(device_id=device_id, since=since, limit=limit)
                if not readings and since is not None:
                    all_dev = self.db.get_readings(device_id=device_id, since=None, limit=limit)
                    if all_dev:
                        cutoff = all_dev[-1].timestamp - timedelta(minutes=minutes)
                        readings = [r for r in all_dev if r.timestamp >= cutoff]
            if not readings:
                with self._lock:
                    mem = list(self._history[device_id])
                if since is not None and mem:
                    filtered = [r for r in mem if r.timestamp >= since]
                    if not filtered:
                        cutoff = mem[-1].timestamp - timedelta(minutes=minutes)
                        filtered = [r for r in mem if r.timestamp >= cutoff]
                    readings = filtered[-limit:]
                else:
                    readings = mem[-limit:]
            result[device_id] = readings
        return result

    def get_field_history(self, device_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """Return recent readings for a specific device from memory or database."""
        if device_id not in self._history:
            return []
        if self.db is not None:
            rows = self.db.get_readings(device_id=device_id, limit=limit)
            if rows:
                return [r.to_dict() for r in rows]
        with self._lock:
            return [r.to_dict() for r in list(self._history[device_id])[-limit:]]

    def get_recent_events_fallback(
        self,
        device_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return in-memory recent alerts if database is offline."""
        with self._lock:
            events = list(self._recent_events)
        if device_id and device_id != "all":
            events = [e for e in events if e.get("device_id") == device_id]
        return events[:limit]
