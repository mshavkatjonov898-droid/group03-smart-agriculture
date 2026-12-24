"""Group 3 Smart Agriculture analytics and configurable anomaly detection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone
from typing import Any

from app.config import AppConfig, DEVICE_IDS, DEVICE_META
from app.models import TelemetryReading


@dataclass
class AlertEvent:
    """Abnormal condition detected for a simulated agricultural field."""

    device_id: str
    topic: str
    run_id: str
    sequence: int
    event_type: str  # "dry_soil", "low_tank", "abnormal_ph"
    severity: str    # "warning" or "critical"
    metric_name: str
    metric_value: float
    threshold_value: float
    message: str
    recorded_at: str  # ISO-8601 UTC string

    def to_dict(self) -> dict[str, Any]:
        """Serialize alert event to dictionary."""
        return {
            "device_id": self.device_id,
            "topic": self.topic,
            "run_id": self.run_id,
            "sequence": self.sequence,
            "event_type": self.event_type,
            "severity": self.severity,
            "metric_name": self.metric_name,
            "metric_value": self.metric_value,
            "threshold_value": self.threshold_value,
            "message": self.message,
            "recorded_at": self.recorded_at,
        }


class AgricultureAnalytics:
    """Calculates Group 3 indicators and evaluates configurable anomaly rules."""

    MAX_INTEGRATION_GAP_SECONDS = 300.0

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.from_env()

    def get_thresholds(self) -> dict[str, float]:
        return {
            "dry_soil_threshold_pct": self.config.dry_soil_threshold_pct,
            "low_tank_threshold_pct": self.config.low_tank_threshold_pct,
            "soil_ph_min": self.config.soil_ph_min,
            "soil_ph_max": self.config.soil_ph_max,
        }

    def evaluate_alerts(self, reading: TelemetryReading) -> list[AlertEvent]:
        """Check a reading against configurable thresholds:
        - dry_soil: reading.soil_moisture_percent < config.dry_soil_threshold_pct
        - low_tank: reading.tank_level_percent < config.low_tank_threshold_pct
        - abnormal_ph: reading.soil_ph < config.soil_ph_min or reading.soil_ph > config.soil_ph_max
        """
        alerts: list[AlertEvent] = []
        ts_utc = (
            reading.timestamp.astimezone(timezone.utc)
            if reading.timestamp.tzinfo
            else reading.timestamp.replace(tzinfo=timezone.utc)
        )
        recorded_at = ts_utc.isoformat().replace("+00:00", "Z")

        # 1. Dry soil alert
        if reading.soil_moisture_percent < self.config.dry_soil_threshold_pct:
            severity = (
                "critical"
                if reading.soil_moisture_percent < self.config.dry_soil_threshold_pct * 0.5
                else "warning"
            )
            alerts.append(
                AlertEvent(
                    device_id=reading.device_id,
                    topic=reading.topic,
                    run_id=reading.run_id,
                    sequence=reading.sequence,
                    event_type="dry_soil",
                    severity=severity,
                    metric_name="soil_moisture_percent",
                    metric_value=reading.soil_moisture_percent,
                    threshold_value=self.config.dry_soil_threshold_pct,
                    message=(
                        f"Dry soil detected on {reading.device_id}: "
                        f"{reading.soil_moisture_percent:.1f}% < {self.config.dry_soil_threshold_pct:.1f}%"
                    ),
                    recorded_at=recorded_at,
                )
            )

        # 2. Low water tank alert
        if reading.tank_level_percent < self.config.low_tank_threshold_pct:
            severity = (
                "critical"
                if reading.tank_level_percent < self.config.low_tank_threshold_pct * 0.5
                else "warning"
            )
            alerts.append(
                AlertEvent(
                    device_id=reading.device_id,
                    topic=reading.topic,
                    run_id=reading.run_id,
                    sequence=reading.sequence,
                    event_type="low_tank",
                    severity=severity,
                    metric_name="tank_level_percent",
                    metric_value=reading.tank_level_percent,
                    threshold_value=self.config.low_tank_threshold_pct,
                    message=(
                        f"Low water tank level on {reading.device_id}: "
                        f"{reading.tank_level_percent:.1f}% < {self.config.low_tank_threshold_pct:.1f}%"
                    ),
                    recorded_at=recorded_at,
                )
            )

        # 3. Abnormal soil pH (acidic or alkaline)
        if reading.soil_ph < self.config.soil_ph_min:
            deviation = self.config.soil_ph_min - reading.soil_ph
            alerts.append(
                AlertEvent(
                    device_id=reading.device_id,
                    topic=reading.topic,
                    run_id=reading.run_id,
                    sequence=reading.sequence,
                    event_type="abnormal_ph",
                    severity="critical" if deviation >= 1.0 else "warning",
                    metric_name="soil_ph",
                    metric_value=reading.soil_ph,
                    threshold_value=self.config.soil_ph_min,
                    message=(
                        f"Acidic soil pH on {reading.device_id}: "
                        f"{reading.soil_ph:.2f} < {self.config.soil_ph_min:.2f}"
                    ),
                    recorded_at=recorded_at,
                )
            )
        elif reading.soil_ph > self.config.soil_ph_max:
            deviation = reading.soil_ph - self.config.soil_ph_max
            alerts.append(
                AlertEvent(
                    device_id=reading.device_id,
                    topic=reading.topic,
                    run_id=reading.run_id,
                    sequence=reading.sequence,
                    event_type="abnormal_ph",
                    severity="critical" if deviation >= 1.0 else "warning",
                    metric_name="soil_ph",
                    metric_value=reading.soil_ph,
                    threshold_value=self.config.soil_ph_max,
                    message=(
                        f"Alkaline soil pH on {reading.device_id}: "
                        f"{reading.soil_ph:.2f} > {self.config.soil_ph_max:.2f}"
                    ),
                    recorded_at=recorded_at,
                )
            )

        return alerts

    def calculate_average_moisture(self, readings: list[TelemetryReading]) -> float | None:
        """Return mean soil_moisture_percent rounded to 2 decimals, or None if readings is empty."""
        if not readings:
            return None
        mean_val = sum(r.soil_moisture_percent for r in readings) / len(readings)
        return round(mean_val, 2)

    def estimate_water_usage_liters(self, readings: list[TelemetryReading]) -> float:
        """Estimate irrigation water usage in liters from flow_l_min and elapsed time
        across chronologically ordered readings of a device.
        """
        if len(readings) < 2:
            return 0.0

        ordered = sorted(readings, key=lambda r: (r.timestamp, r.sequence))
        total_liters = 0.0

        for prev, curr in zip(ordered, ordered[1:]):
            dt_seconds = (curr.timestamp - prev.timestamp).total_seconds()
            if dt_seconds <= 0.0 or dt_seconds > self.MAX_INTEGRATION_GAP_SECONDS:
                continue

            flow_prev = prev.flow_l_min if (prev.irrigation_active or prev.flow_l_min > 0.0) else 0.0
            flow_curr = curr.flow_l_min if (curr.irrigation_active or curr.flow_l_min > 0.0) else 0.0

            if flow_prev > 0.0 and flow_curr > 0.0:
                avg_flow_lpm = (flow_prev + flow_curr) / 2.0
            elif flow_curr > 0.0:
                avg_flow_lpm = flow_curr
            elif flow_prev > 0.0:
                avg_flow_lpm = flow_prev
            else:
                continue

            total_liters += avg_flow_lpm * (dt_seconds / 60.0)

        return round(total_liters, 2)

    def build_summary(
        self,
        latest_by_device: dict[str, TelemetryReading],
        history_by_device: dict[str, list[TelemetryReading]],
    ) -> dict[str, Any]:
        """Return cross-field comparison summary."""
        latest_list = [latest_by_device[d] for d in DEVICE_IDS if d in latest_by_device]
        avg_moisture = self.calculate_average_moisture(latest_list)

        per_field: dict[str, dict[str, Any]] = {}
        active_irrigation_fields: list[str] = []
        total_liters = 0.0

        for device_id in DEVICE_IDS:
            meta = DEVICE_META[device_id]
            latest = latest_by_device.get(device_id)
            history = history_by_device.get(device_id, [])
            estimated_liters = self.estimate_water_usage_liters(history)
            total_liters += estimated_liters

            if latest is not None and latest.irrigation_active:
                active_irrigation_fields.append(device_id)

            per_field[device_id] = {
                "device_id": device_id,
                "name": meta["name"],
                "crop": meta["crop"],
                "available": latest is not None,
                "soil_moisture_percent": latest.soil_moisture_percent if latest else None,
                "soil_temperature_c": latest.soil_temperature_c if latest else None,
                "air_temperature_c": latest.air_temperature_c if latest else None,
                "humidity_percent": latest.humidity_percent if latest else None,
                "soil_ph": latest.soil_ph if latest else None,
                "tank_level_percent": latest.tank_level_percent if latest else None,
                "flow_l_min": latest.flow_l_min if latest else None,
                "irrigation_active": latest.irrigation_active if latest else None,
                "light_lux": latest.light_lux if latest else None,
                "rainfall_mm_h": latest.rainfall_mm_h if latest else None,
                "wind_speed_m_s": latest.wind_speed_m_s if latest else None,
                "soil_ec_ms_cm": latest.soil_ec_ms_cm if latest else None,
                "estimated_water_liters": estimated_liters,
            }

        return {
            "avg_soil_moisture_pct": avg_moisture,
            "total_estimated_water_liters": round(total_liters, 2),
            "active_irrigation_fields": active_irrigation_fields,
            "active_irrigation_count": len(active_irrigation_fields),
            "reporting_fields_count": len(latest_list),
            "per_field": per_field,
            "thresholds": self.get_thresholds(),
        }
