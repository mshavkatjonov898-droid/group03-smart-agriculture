"""Flask routes: dashboard view, JSON APIs, health check, and Matplotlib chart endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Flask, Response, jsonify, render_template, request

from app.config import DEVICE_IDS, DEVICE_META, TELEMETRY_FIELDS, TELEMETRY_SPECS


def _parse_int_param(name: str, default: int, min_val: int, max_val: int) -> int:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Query parameter {name!r} must be an integer") from exc
    if value < min_val or value > max_val:
        raise ValueError(f"Query parameter {name!r} must be between {min_val} and {max_val}")
    return value


def _parse_device_param(default: str = "all") -> str:
    device = (request.args.get("device") or default).strip()
    if device != "all" and device not in DEVICE_IDS:
        raise ValueError(f"Unknown device {device!r}; expected 'all' or one of {list(DEVICE_IDS)}")
    return device


def register_routes(app: Flask) -> None:
    """Register all routes on the given Flask application instance."""

    @app.get("/")
    def index() -> str:
        cfg = app.extensions["config"]
        return render_template(
            "index.html",
            device_ids=DEVICE_IDS,
            device_meta=DEVICE_META,
            telemetry_fields=TELEMETRY_FIELDS,
            telemetry_specs=TELEMETRY_SPECS,
            topic_prefix=cfg.mqtt_topic_prefix,
            default_minutes=cfg.default_chart_minutes,
        )

    @app.get("/health")
    def health():
        mqtt_svc = app.extensions["mqtt_service"]
        db = app.extensions["db"]
        return (
            jsonify(
                {
                    "status": "ok",
                    "service": "group03-smart-agriculture",
                    "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "mqtt_status": mqtt_svc.get_status().get("status"),
                    "db_backend": getattr(db, "backend", "unknown"),
                }
            ),
            200,
        )

    @app.get("/api/status")
    def api_status():
        cfg = app.extensions["config"]
        mqtt_svc = app.extensions["mqtt_service"]
        db = app.extensions["db"]
        analytics = app.extensions["analytics"]
        return jsonify(
            {
                "server_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "mqtt": mqtt_svc.get_status(),
                "database": db.get_diagnostics() if hasattr(db, "get_diagnostics") else {},
                "thresholds": analytics.get_thresholds(),
                "stale_after_seconds": cfg.stale_after_seconds,
            }
        )

    @app.get("/api/fields")
    def api_fields():
        mqtt_svc = app.extensions["mqtt_service"]
        return jsonify(
            {
                "server_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "telemetry_specs": TELEMETRY_SPECS,
                "fields": mqtt_svc.get_fields_snapshot(),
            }
        )

    @app.get("/api/fields/<device_id>")
    def api_field_detail(device_id: str):
        if device_id not in DEVICE_IDS:
            return jsonify({"error": f"Unknown device_id: {device_id}"}), 404
        try:
            limit = _parse_int_param("limit", 100, 1, 1000)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        mqtt_svc = app.extensions["mqtt_service"]
        snapshot = mqtt_svc.get_fields_snapshot()[device_id]
        history = mqtt_svc.get_field_history(device_id, limit=limit)
        return jsonify({"field": snapshot, "history": history})

    @app.get("/api/analytics")
    def api_analytics():
        cfg = app.extensions["config"]
        mqtt_svc = app.extensions["mqtt_service"]
        analytics = app.extensions["analytics"]
        try:
            minutes = _parse_int_param("minutes", cfg.default_chart_minutes, 1, 10080)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        latest_by_device = mqtt_svc.get_latest_readings()
        history_by_device = mqtt_svc.get_history_by_device(
            device_filter="all",
            minutes=minutes,
            limit=cfg.history_limit,
        )
        summary = analytics.build_summary(latest_by_device, history_by_device)
        summary["window_minutes"] = minutes
        summary["server_time"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        return jsonify(summary)

    @app.get("/api/events")
    def api_events():
        db = app.extensions["db"]
        mqtt_svc = app.extensions["mqtt_service"]
        try:
            device = _parse_device_param(default="all")
            limit = _parse_int_param("limit", 100, 1, 500)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        device_arg = None if device == "all" else device
        events = db.get_events(device_id=device_arg, limit=limit)
        if not events and hasattr(mqtt_svc, "get_recent_events_fallback"):
            events = mqtt_svc.get_recent_events_fallback(device_id=device_arg, limit=limit)

        return jsonify(
            {
                "device": device,
                "count": len(events),
                "events": events,
            }
        )

    @app.get("/api/charts/moisture")
    def api_chart_moisture():
        cfg = app.extensions["config"]
        mqtt_svc = app.extensions["mqtt_service"]
        charts = app.extensions["charts"]
        try:
            device = _parse_device_param(default="all")
            minutes = _parse_int_param("minutes", cfg.default_chart_minutes, 1, 10080)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        history_by_device = mqtt_svc.get_history_by_device(
            device_filter=device,
            minutes=minutes,
            limit=cfg.history_limit,
        )
        png_bytes = charts.generate_moisture_chart(
            history_by_device,
            device_filter=device,
            minutes=minutes,
        )
        return Response(
            png_bytes,
            mimetype="image/png",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )

    @app.get("/api/charts/irrigation")
    def api_chart_irrigation():
        cfg = app.extensions["config"]
        mqtt_svc = app.extensions["mqtt_service"]
        charts = app.extensions["charts"]
        try:
            device = _parse_device_param(default="all")
            minutes = _parse_int_param("minutes", cfg.default_chart_minutes, 1, 10080)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        history_by_device = mqtt_svc.get_history_by_device(
            device_filter=device,
            minutes=minutes,
            limit=cfg.history_limit,
        )
        png_bytes = charts.generate_irrigation_chart(
            history_by_device,
            device_filter=device,
            minutes=minutes,
        )
        return Response(
            png_bytes,
            mimetype="image/png",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )
