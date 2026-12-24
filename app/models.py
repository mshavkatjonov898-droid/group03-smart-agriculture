"""OOP domain models and payload validation for Group 3 Smart Agriculture."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.config import (
    ALLOWED_TOPICS,
    DEVICE_META,
    METADATA_FIELDS,
    TELEMETRY_FIELDS,
    TELEMETRY_SPECS,
)


class PayloadValidationError(ValueError):
    """Raised when an incoming MQTT payload fails JSON, schema, or range validation."""


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_dt.isoformat().replace("+00:00", "Z")


def _parse_iso_timestamp(raw: Any) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise PayloadValidationError("Metadata field 'timestamp' must be a non-empty ISO-8601 string")
    text = raw.strip()
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise PayloadValidationError(f"Invalid ISO-8601 timestamp: {raw!r}") from exc
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _reject_nonfinite(constant: str) -> None:
    raise PayloadValidationError(f"Non-finite JSON numeric constant is not allowed: {constant}")


@dataclass
class TelemetryReading:
    """Validated Group 3 telemetry reading combining 5 metadata and 12 telemetry fields."""

    topic: str
    device_id: str
    timestamp: datetime
    run_id: str
    sequence: int
    synthetic: bool

    soil_moisture_percent: float
    air_temperature_c: float
    humidity_percent: float
    soil_temperature_c: float
    soil_ph: float
    light_lux: float
    tank_level_percent: float
    flow_l_min: float
    rainfall_mm_h: float
    wind_speed_m_s: float
    irrigation_active: bool
    soil_ec_ms_cm: float

    received_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize reading to a JSON-friendly dictionary with ISO-8601 timestamps."""
        return {
            "topic": self.topic,
            "device_id": self.device_id,
            "timestamp": _iso_utc(self.timestamp),
            "received_at": _iso_utc(self.received_at),
            "run_id": self.run_id,
            "sequence": self.sequence,
            "synthetic": self.synthetic,
            "soil_moisture_percent": self.soil_moisture_percent,
            "air_temperature_c": self.air_temperature_c,
            "humidity_percent": self.humidity_percent,
            "soil_temperature_c": self.soil_temperature_c,
            "soil_ph": self.soil_ph,
            "light_lux": self.light_lux,
            "tank_level_percent": self.tank_level_percent,
            "flow_l_min": self.flow_l_min,
            "rainfall_mm_h": self.rainfall_mm_h,
            "wind_speed_m_s": self.wind_speed_m_s,
            "irrigation_active": self.irrigation_active,
            "soil_ec_ms_cm": self.soil_ec_ms_cm,
        }


@dataclass
class FieldState:
    """Thread-safe snapshot representation of a single agricultural field device."""

    device_id: str
    name: str
    topic: str
    crop: str
    latest: TelemetryReading | None = None
    last_received_at: datetime | None = None
    reading_count: int = 0
    active_alerts: list[dict[str, Any]] = field(default_factory=list)

    def to_api_dict(
        self,
        now: datetime | None = None,
        stale_after_seconds: float = 15.0,
    ) -> dict[str, Any]:
        """Return API representation including all 12 telemetry fields, age_seconds, and stale flag."""
        now_utc = (
            now.astimezone(timezone.utc)
            if (now is not None and now.tzinfo is not None)
            else (now.replace(tzinfo=timezone.utc) if now is not None else datetime.now(timezone.utc))
        )

        if self.last_received_at is not None:
            last_utc = (
                self.last_received_at.astimezone(timezone.utc)
                if self.last_received_at.tzinfo is not None
                else self.last_received_at.replace(tzinfo=timezone.utc)
            )
            age_seconds: float | None = max(0.0, round((now_utc - last_utc).total_seconds(), 2))
            stale = age_seconds > stale_after_seconds
        else:
            age_seconds = None
            stale = True

        available = self.latest is not None
        status = "unavailable" if not available else ("stale" if stale else "live")

        return {
            "device_id": self.device_id,
            "name": self.name,
            "topic": self.topic,
            "crop": self.crop,
            "available": available,
            "status": status,
            "latest": self.latest.to_dict() if self.latest is not None else None,
            "last_received_at": _iso_utc(self.last_received_at),
            "age_seconds": age_seconds,
            "stale": stale,
            "reading_count": self.reading_count,
            "active_alerts": [dict(a) for a in self.active_alerts],
        }


def extract_device_id(topic: str) -> str | None:
    """Return the allowed device_id ('field01', 'field02', 'field03') for topic, or None if unsupported."""
    if not isinstance(topic, str):
        return None
    return ALLOWED_TOPICS.get(topic.strip())


def parse_telemetry_payload(topic: str, raw_payload: bytes | str) -> TelemetryReading:
    """Parse and validate a Group 3 MQTT JSON payload."""
    expected_device_id = extract_device_id(topic)
    if expected_device_id is None:
        raise PayloadValidationError(f"Unsupported MQTT topic: {topic!r}")

    if isinstance(raw_payload, bytes):
        try:
            text = raw_payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PayloadValidationError("Payload is not valid UTF-8") from exc
    elif isinstance(raw_payload, str):
        text = raw_payload
    else:
        raise PayloadValidationError("Payload must be bytes or str")

    try:
        payload = json.loads(text, parse_constant=_reject_nonfinite)
    except PayloadValidationError:
        raise
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise PayloadValidationError(f"Malformed JSON payload: {exc}") from exc

    if not isinstance(payload, dict):
        raise PayloadValidationError("JSON payload root must be an object")

    # Validate 5 shared metadata fields
    for meta_key in METADATA_FIELDS:
        if meta_key not in payload or payload[meta_key] is None:
            raise PayloadValidationError(f"Missing required metadata field: {meta_key}")

    device_id = payload["device_id"]
    if not isinstance(device_id, str) or device_id != expected_device_id:
        raise PayloadValidationError(
            f"device_id {device_id!r} does not match topic device {expected_device_id!r}"
        )

    timestamp = _parse_iso_timestamp(payload["timestamp"])

    run_id = payload["run_id"]
    if not isinstance(run_id, str) or not run_id.strip():
        raise PayloadValidationError("Metadata field 'run_id' must be a non-empty string")
    run_id = run_id.strip()

    sequence = payload["sequence"]
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise PayloadValidationError("Metadata field 'sequence' must be a positive integer")

    synthetic = payload["synthetic"]
    if not isinstance(synthetic, bool):
        raise PayloadValidationError("Metadata field 'synthetic' must be a boolean")

    # Support flat payloads and nested {"telemetry": {...}} payloads
    if "telemetry" in payload:
        telemetry_obj = payload["telemetry"]
        if not isinstance(telemetry_obj, dict):
            raise PayloadValidationError("Nested 'telemetry' field must be a JSON object")
    else:
        telemetry_obj = payload

    validated: dict[str, Any] = {}
    for field_name in TELEMETRY_FIELDS:
        spec = TELEMETRY_SPECS[field_name]
        if field_name not in telemetry_obj or telemetry_obj[field_name] is None:
            raise PayloadValidationError(f"Missing required telemetry field: {field_name}")

        raw_val = telemetry_obj[field_name]
        expected_type = spec["type"]

        if expected_type == "float":
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
                raise PayloadValidationError(
                    f"Field {field_name!r} must be numeric, got {type(raw_val).__name__}"
                )
            num_val = float(raw_val)
            if not math.isfinite(num_val):
                raise PayloadValidationError(f"Field {field_name!r} must be finite")
            min_val = spec.get("min")
            max_val = spec.get("max")
            if min_val is not None and num_val < min_val:
                raise PayloadValidationError(
                    f"Field {field_name!r} value {num_val} is below minimum {min_val}"
                )
            if max_val is not None and num_val > max_val:
                raise PayloadValidationError(
                    f"Field {field_name!r} value {num_val} exceeds maximum {max_val}"
                )
            validated[field_name] = num_val

        elif expected_type == "bool":
            if not isinstance(raw_val, bool):
                raise PayloadValidationError(
                    f"Field {field_name!r} must be boolean, got {type(raw_val).__name__}"
                )
            validated[field_name] = raw_val

        elif expected_type == "str":
            if not isinstance(raw_val, str):
                raise PayloadValidationError(
                    f"Field {field_name!r} must be a string, got {type(raw_val).__name__}"
                )
            choices = spec.get("choices")
            if choices and raw_val not in choices:
                raise PayloadValidationError(
                    f"Field {field_name!r} value {raw_val!r} not in allowed choices {choices}"
                )
            validated[field_name] = raw_val

    return TelemetryReading(
        topic=topic.strip(),
        device_id=device_id,
        timestamp=timestamp,
        run_id=run_id,
        sequence=sequence,
        synthetic=synthetic,
        received_at=datetime.now(timezone.utc),
        **validated,
    )


def create_initial_field_states() -> dict[str, FieldState]:
    """Create initial empty FieldState objects for all configured Group 3 devices."""
    return {
        device_id: FieldState(
            device_id=device_id,
            name=meta["name"],
            topic=meta["topic"],
            crop=meta["crop"],
        )
        for device_id, meta in DEVICE_META.items()
    }
