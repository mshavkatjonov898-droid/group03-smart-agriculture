"""Database persistence layer (MySQL for runtime, SQLite for isolated offline tests)."""

from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from app.config import AppConfig
from app.models import TelemetryReading

logger = logging.getLogger(__name__)


def _to_utc_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _to_iso_utc(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    return _to_utc_datetime(value).isoformat().replace("+00:00", "Z")


def _to_mysql_dt(value: datetime | str) -> datetime:
    return _to_utc_datetime(value).replace(tzinfo=None)


class DatabaseManager:
    """Thread-safe storage manager for telemetry readings and alert events.

    Supports:
    - `db_backend == "mysql"` using `mysql-connector-python` (with graceful error handling)
    - `db_backend == "sqlite"` using Python's built-in `sqlite3` for isolated offline Pytest runs
    - Duplicate prevention using UNIQUE(topic, run_id, sequence)
    """

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.from_env()
        self.backend = self.config.db_backend.strip().lower()
        self._lock = threading.RLock()
        self._conn: Any | None = None
        self.last_error: str | None = None

        if self.backend not in {"sqlite", "mysql"}:
            raise ValueError(f"Unsupported db_backend: {self.backend!r}")

    def _connect_locked(self) -> Any | None:
        if self.backend == "sqlite":
            if self._conn is None:
                self._conn = sqlite3.connect(
                    self.config.sqlite_path,
                    check_same_thread=False,
                )
                self._conn.row_factory = sqlite3.Row
            return self._conn

        try:
            import mysql.connector  # type: ignore

            if self._conn is not None and self._conn.is_connected():
                return self._conn

            self._conn = mysql.connector.connect(
                host=self.config.mysql_host,
                port=self.config.mysql_port,
                user=self.config.mysql_user,
                password=self.config.mysql_password,
                database=self.config.mysql_database,
                connection_timeout=5,
                autocommit=False,
            )
            self.last_error = None
            return self._conn
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("MySQL unavailable (%s); continuing in degraded mode", exc)
            self._conn = None
            return None

    def initialize(self) -> None:
        """Create required tables (`telemetry_readings`, `alert_events`) if they do not exist."""
        with self._lock:
            conn = self._connect_locked()
            if conn is None:
                return

            if self.backend == "sqlite":
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS telemetry_readings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        topic TEXT NOT NULL,
                        device_id TEXT NOT NULL,
                        recorded_at TEXT NOT NULL,
                        received_at TEXT NOT NULL,
                        run_id TEXT NOT NULL,
                        sequence INTEGER NOT NULL,
                        synthetic INTEGER NOT NULL DEFAULT 1,
                        soil_moisture_percent REAL NOT NULL,
                        air_temperature_c REAL NOT NULL,
                        humidity_percent REAL NOT NULL,
                        soil_temperature_c REAL NOT NULL,
                        soil_ph REAL NOT NULL,
                        light_lux REAL NOT NULL,
                        tank_level_percent REAL NOT NULL,
                        flow_l_min REAL NOT NULL,
                        rainfall_mm_h REAL NOT NULL,
                        wind_speed_m_s REAL NOT NULL,
                        irrigation_active INTEGER NOT NULL,
                        soil_ec_ms_cm REAL NOT NULL,
                        UNIQUE (topic, run_id, sequence)
                    )
                    """
                )
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_telemetry_device_time
                    ON telemetry_readings (device_id, recorded_at)
                    """
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS alert_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        device_id TEXT NOT NULL,
                        topic TEXT NOT NULL,
                        run_id TEXT NOT NULL,
                        sequence INTEGER NOT NULL,
                        event_type TEXT NOT NULL,
                        severity TEXT NOT NULL,
                        metric_name TEXT NOT NULL,
                        metric_value REAL NOT NULL,
                        threshold_value REAL NOT NULL,
                        message TEXT NOT NULL,
                        recorded_at TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        UNIQUE (topic, run_id, sequence, event_type)
                    )
                    """
                )
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_alerts_device_time
                    ON alert_events (device_id, recorded_at)
                    """
                )
                conn.commit()
                cursor.close()
                return

            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS telemetry_readings (
                        id BIGINT AUTO_INCREMENT PRIMARY KEY,
                        topic VARCHAR(128) NOT NULL,
                        device_id VARCHAR(32) NOT NULL,
                        recorded_at DATETIME(3) NOT NULL,
                        received_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
                        run_id VARCHAR(64) NOT NULL,
                        sequence INT NOT NULL,
                        synthetic BOOLEAN NOT NULL DEFAULT TRUE,
                        soil_moisture_percent DOUBLE NOT NULL,
                        air_temperature_c DOUBLE NOT NULL,
                        humidity_percent DOUBLE NOT NULL,
                        soil_temperature_c DOUBLE NOT NULL,
                        soil_ph DOUBLE NOT NULL,
                        light_lux DOUBLE NOT NULL,
                        tank_level_percent DOUBLE NOT NULL,
                        flow_l_min DOUBLE NOT NULL,
                        rainfall_mm_h DOUBLE NOT NULL,
                        wind_speed_m_s DOUBLE NOT NULL,
                        irrigation_active BOOLEAN NOT NULL,
                        soil_ec_ms_cm DOUBLE NOT NULL,
                        UNIQUE KEY uq_telemetry_dedup (topic, run_id, sequence),
                        INDEX idx_telemetry_device_time (device_id, recorded_at),
                        INDEX idx_telemetry_recorded_at (recorded_at)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS alert_events (
                        id BIGINT AUTO_INCREMENT PRIMARY KEY,
                        device_id VARCHAR(32) NOT NULL,
                        topic VARCHAR(128) NOT NULL,
                        run_id VARCHAR(64) NOT NULL,
                        sequence INT NOT NULL,
                        event_type VARCHAR(32) NOT NULL,
                        severity VARCHAR(16) NOT NULL,
                        metric_name VARCHAR(64) NOT NULL,
                        metric_value DOUBLE NOT NULL,
                        threshold_value DOUBLE NOT NULL,
                        message VARCHAR(255) NOT NULL,
                        recorded_at DATETIME(3) NOT NULL,
                        created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
                        UNIQUE KEY uq_alert_dedup (topic, run_id, sequence, event_type),
                        INDEX idx_alerts_device_time (device_id, recorded_at),
                        INDEX idx_alerts_type_time (event_type, recorded_at)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                conn.commit()
                cursor.close()
                self.last_error = None
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to initialize MySQL schema: %s", exc)

    def _row_to_reading(self, row: dict[str, Any]) -> TelemetryReading:
        return TelemetryReading(
            topic=str(row["topic"]),
            device_id=str(row["device_id"]),
            timestamp=_to_utc_datetime(row["recorded_at"]),
            received_at=_to_utc_datetime(row["received_at"]) if row.get("received_at") else None,
            run_id=str(row["run_id"]),
            sequence=int(row["sequence"]),
            synthetic=bool(row["synthetic"]),
            soil_moisture_percent=float(row["soil_moisture_percent"]),
            air_temperature_c=float(row["air_temperature_c"]),
            humidity_percent=float(row["humidity_percent"]),
            soil_temperature_c=float(row["soil_temperature_c"]),
            soil_ph=float(row["soil_ph"]),
            light_lux=float(row["light_lux"]),
            tank_level_percent=float(row["tank_level_percent"]),
            flow_l_min=float(row["flow_l_min"]),
            rainfall_mm_h=float(row["rainfall_mm_h"]),
            wind_speed_m_s=float(row["wind_speed_m_s"]),
            irrigation_active=bool(row["irrigation_active"]),
            soil_ec_ms_cm=float(row["soil_ec_ms_cm"]),
        )

    def save_reading(self, reading: TelemetryReading) -> bool:
        """Persist a telemetry reading. Return True if inserted, False if duplicate."""
        received = reading.received_at or datetime.now(timezone.utc)

        with self._lock:
            conn = self._connect_locked()
            if conn is None:
                return True  # Degraded mode: do not misclassify as duplicate

            if self.backend == "sqlite":
                sql = """
                    INSERT OR IGNORE INTO telemetry_readings (
                        topic, device_id, recorded_at, received_at, run_id, sequence,
                        synthetic, soil_moisture_percent, air_temperature_c, humidity_percent,
                        soil_temperature_c, soil_ph, light_lux, tank_level_percent,
                        flow_l_min, rainfall_mm_h, wind_speed_m_s, irrigation_active,
                        soil_ec_ms_cm
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                params = (
                    reading.topic,
                    reading.device_id,
                    _to_iso_utc(reading.timestamp),
                    _to_iso_utc(received),
                    reading.run_id,
                    reading.sequence,
                    int(reading.synthetic),
                    reading.soil_moisture_percent,
                    reading.air_temperature_c,
                    reading.humidity_percent,
                    reading.soil_temperature_c,
                    reading.soil_ph,
                    reading.light_lux,
                    reading.tank_level_percent,
                    reading.flow_l_min,
                    reading.rainfall_mm_h,
                    reading.wind_speed_m_s,
                    int(reading.irrigation_active),
                    reading.soil_ec_ms_cm,
                )
                cursor = conn.cursor()
                cursor.execute(sql, params)
                inserted = cursor.rowcount == 1
                conn.commit()
                cursor.close()
                return inserted

            sql = """
                INSERT IGNORE INTO telemetry_readings (
                    topic, device_id, recorded_at, received_at, run_id, sequence,
                    synthetic, soil_moisture_percent, air_temperature_c, humidity_percent,
                    soil_temperature_c, soil_ph, light_lux, tank_level_percent,
                    flow_l_min, rainfall_mm_h, wind_speed_m_s, irrigation_active,
                    soil_ec_ms_cm
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            params = (
                reading.topic,
                reading.device_id,
                _to_mysql_dt(reading.timestamp),
                _to_mysql_dt(received),
                reading.run_id,
                reading.sequence,
                reading.synthetic,
                reading.soil_moisture_percent,
                reading.air_temperature_c,
                reading.humidity_percent,
                reading.soil_temperature_c,
                reading.soil_ph,
                reading.light_lux,
                reading.tank_level_percent,
                reading.flow_l_min,
                reading.rainfall_mm_h,
                reading.wind_speed_m_s,
                reading.irrigation_active,
                reading.soil_ec_ms_cm,
            )
            try:
                cursor = conn.cursor()
                cursor.execute(sql, params)
                inserted = cursor.rowcount == 1
                conn.commit()
                cursor.close()
                self.last_error = None
                return inserted
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to save telemetry reading to MySQL: %s", exc)
                try:
                    conn.rollback()
                except Exception:
                    pass
                return True

    def get_readings(
        self,
        device_id: str | None = None,
        since: datetime | None = None,
        limit: int = 500,
    ) -> list[TelemetryReading]:
        """Query stored telemetry readings ordered chronologically (oldest to newest)."""
        safe_limit = max(1, min(int(limit), 5000))
        with self._lock:
            conn = self._connect_locked()
            if conn is None:
                return []

            placeholder = "?" if self.backend == "sqlite" else "%s"
            clauses: list[str] = []
            params: list[Any] = []

            if device_id and device_id != "all":
                clauses.append(f"device_id = {placeholder}")
                params.append(device_id)
            if since is not None:
                clauses.append(f"recorded_at >= {placeholder}")
                params.append(_to_iso_utc(since) if self.backend == "sqlite" else _to_mysql_dt(since))

            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            sql = (
                f"SELECT * FROM telemetry_readings {where_sql} "
                f"ORDER BY recorded_at DESC, id DESC LIMIT {placeholder}"
            )
            params.append(safe_limit)

            try:
                if self.backend == "sqlite":
                    cursor = conn.cursor()
                    cursor.execute(sql, tuple(params))
                    rows = [dict(r) for r in cursor.fetchall()]
                    cursor.close()
                else:
                    cursor = conn.cursor(dictionary=True)
                    cursor.execute(sql, tuple(params))
                    rows = list(cursor.fetchall())
                    cursor.close()
                rows.reverse()
                return [self._row_to_reading(row) for row in rows]
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to query readings: %s", exc)
                return []

    def get_latest_readings(self) -> dict[str, TelemetryReading]:
        """Return the most recent TelemetryReading for each device_id present in storage."""
        with self._lock:
            conn = self._connect_locked()
            if conn is None:
                return {}

            sql = """
                SELECT * FROM (
                    SELECT t.*,
                           ROW_NUMBER() OVER (
                               PARTITION BY device_id
                               ORDER BY recorded_at DESC, sequence DESC, id DESC
                           ) AS rn
                    FROM telemetry_readings t
                ) ranked
                WHERE rn = 1
            """
            try:
                if self.backend == "sqlite":
                    cursor = conn.cursor()
                    cursor.execute(sql)
                    rows = [dict(r) for r in cursor.fetchall()]
                    cursor.close()
                else:
                    cursor = conn.cursor(dictionary=True)
                    cursor.execute(sql)
                    rows = list(cursor.fetchall())
                    cursor.close()
                return {row["device_id"]: self._row_to_reading(row) for row in rows}
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to query latest readings: %s", exc)
                return {}

    def save_event(self, event: dict[str, Any]) -> bool:
        """Persist an abnormal alert event. Return True if inserted, False if duplicate."""
        created_at = datetime.now(timezone.utc)
        seq = int(event["sequence"])
        with self._lock:
            conn = self._connect_locked()
            if conn is None:
                return False

            if self.backend == "sqlite":
                sql = """
                    INSERT OR IGNORE INTO alert_events (
                        device_id, topic, run_id, sequence, event_type, severity,
                        metric_name, metric_value, threshold_value, message, recorded_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                params = (
                    event["device_id"],
                    event["topic"],
                    event["run_id"],
                    seq,
                    event["event_type"],
                    event["severity"],
                    event["metric_name"],
                    float(event["metric_value"]),
                    float(event["threshold_value"]),
                    event["message"],
                    _to_iso_utc(event["recorded_at"]),
                    _to_iso_utc(created_at),
                )
                cursor = conn.cursor()
                cursor.execute(sql, params)
                inserted = cursor.rowcount == 1
                conn.commit()
                cursor.close()
                return inserted

            sql = """
                INSERT IGNORE INTO alert_events (
                    device_id, topic, run_id, sequence, event_type, severity,
                    metric_name, metric_value, threshold_value, message, recorded_at, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            params = (
                event["device_id"],
                event["topic"],
                event["run_id"],
                seq,
                event["event_type"],
                event["severity"],
                event["metric_name"],
                float(event["metric_value"]),
                float(event["threshold_value"]),
                event["message"],
                _to_mysql_dt(event["recorded_at"]),
                _to_mysql_dt(created_at),
            )
            try:
                cursor = conn.cursor()
                cursor.execute(sql, params)
                inserted = cursor.rowcount == 1
                conn.commit()
                cursor.close()
                self.last_error = None
                return inserted
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to save alert event to MySQL: %s", exc)
                try:
                    conn.rollback()
                except Exception:
                    pass
                return False

    def get_events(
        self,
        device_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return recent alert events ordered newest first."""
        safe_limit = max(1, min(int(limit), 1000))
        with self._lock:
            conn = self._connect_locked()
            if conn is None:
                return []

            placeholder = "?" if self.backend == "sqlite" else "%s"
            params: list[Any] = []
            where_sql = ""
            if device_id and device_id != "all":
                where_sql = f"WHERE device_id = {placeholder}"
                params.append(device_id)
            params.append(safe_limit)

            sql = (
                f"SELECT device_id, topic, run_id, sequence, event_type, severity, "
                f"metric_name, metric_value, threshold_value, message, recorded_at, created_at "
                f"FROM alert_events {where_sql} "
                f"ORDER BY recorded_at DESC, id DESC LIMIT {placeholder}"
            )
            try:
                if self.backend == "sqlite":
                    cursor = conn.cursor()
                    cursor.execute(sql, tuple(params))
                    rows = [dict(r) for r in cursor.fetchall()]
                    cursor.close()
                else:
                    cursor = conn.cursor(dictionary=True)
                    cursor.execute(sql, tuple(params))
                    rows = list(cursor.fetchall())
                    cursor.close()

                result: list[dict[str, Any]] = []
                for row in rows:
                    result.append(
                        {
                            "device_id": str(row["device_id"]),
                            "topic": str(row["topic"]),
                            "run_id": str(row["run_id"]),
                            "sequence": int(row["sequence"]),
                            "event_type": str(row["event_type"]),
                            "severity": str(row["severity"]),
                            "metric_name": str(row["metric_name"]),
                            "metric_value": float(row["metric_value"]),
                            "threshold_value": float(row["threshold_value"]),
                            "message": str(row["message"]),
                            "recorded_at": _to_iso_utc(row["recorded_at"]),
                            "created_at": _to_iso_utc(row.get("created_at")),
                        }
                    )
                return result
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Failed to query alert events: %s", exc)
                return []

    def get_diagnostics(self) -> dict[str, Any]:
        """Return database backend connectivity diagnostics."""
        with self._lock:
            connected = False
            if self.backend == "sqlite":
                connected = self._conn is not None
            elif self._conn is not None:
                try:
                    connected = bool(self._conn.is_connected())
                except Exception:
                    connected = False
            return {
                "backend": self.backend,
                "connected": connected,
                "last_error": self.last_error,
            }

    def close(self) -> None:
        """Close database connections cleanly."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
