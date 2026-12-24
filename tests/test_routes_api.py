"""Offline tests for Flask availability, JSON APIs, and Matplotlib PNG chart endpoints."""

from __future__ import annotations

import json

from app.config import DEVICE_IDS, TELEMETRY_FIELDS

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def test_health_and_dashboard_available_without_sensor_data(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert b"Smart Agriculture" in home.data


def test_api_status_returns_mqtt_diagnostics(client):
    resp = client.get("/api/status")
    assert resp.status_code == 200
    body = resp.get_json()
    assert "mqtt" in body
    assert "status" in body["mqtt"]
    assert "topic_prefix" in body["mqtt"]
    assert body["mqtt"]["topic_prefix"] == "group03/#"


def test_api_fields_returns_all_12_fields_and_unknown_field_404(
    client, mqtt_service, sample_payloads
):
    sample = sample_payloads["field01_normal"]
    mqtt_service.handle_message(sample["topic"], json.dumps(sample["payload"]).encode("utf-8"))

    resp = client.get("/api/fields")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "fields" in data
    for dev in DEVICE_IDS:
        assert dev in data["fields"]

    field01 = data["fields"]["field01"]
    assert field01["latest"] is not None
    for key in TELEMETRY_FIELDS:
        assert key in field01["latest"]

    # Unknown device must return JSON 404
    missing = client.get("/api/fields/field99")
    assert missing.status_code == 404


def test_api_analytics_returns_cross_field_indicators(
    client, mqtt_service, sample_payloads
):
    for key in ("field01_normal", "field01_normal_next", "field02_dry_soil"):
        sample = sample_payloads[key]
        mqtt_service.handle_message(sample["topic"], json.dumps(sample["payload"]).encode("utf-8"))

    resp = client.get("/api/analytics")
    assert resp.status_code == 200
    body = resp.get_json()
    assert "avg_soil_moisture_pct" in body
    assert "total_estimated_water_liters" in body
    assert body["total_estimated_water_liters"] >= 11.9


def test_api_events_returns_detected_abnormal_conditions(
    client, mqtt_service, sample_payloads
):
    for key in ("field02_dry_soil", "field03_low_tank_and_alkaline_ph"):
        sample = sample_payloads[key]
        mqtt_service.handle_message(sample["topic"], json.dumps(sample["payload"]).encode("utf-8"))

    resp = client.get("/api/events")
    assert resp.status_code == 200
    body = resp.get_json()
    assert "events" in body
    found_types = {ev["event_type"] for ev in body["events"]}
    assert {"dry_soil", "low_tank", "abnormal_ph"}.issubset(found_types)


def test_matplotlib_chart_endpoints_return_valid_png(
    client, mqtt_service, sample_payloads
):
    # Must work even when database is empty
    empty_moisture = client.get("/api/charts/moisture?device=all&minutes=60")
    assert empty_moisture.status_code == 200
    assert empty_moisture.mimetype == "image/png"
    assert empty_moisture.data.startswith(PNG_SIGNATURE)

    # Seed sample data and test both charts with device & time range selectors
    for key in ("field01_normal", "field01_normal_next", "field03_low_tank_and_alkaline_ph"):
        sample = sample_payloads[key]
        mqtt_service.handle_message(sample["topic"], json.dumps(sample["payload"]).encode("utf-8"))

    moisture = client.get("/api/charts/moisture?device=field01&minutes=60")
    assert moisture.status_code == 200
    assert moisture.mimetype == "image/png"
    assert moisture.data.startswith(PNG_SIGNATURE)

    irrigation = client.get("/api/charts/irrigation?device=all&minutes=120")
    assert irrigation.status_code == 200
    assert irrigation.mimetype == "image/png"
    assert irrigation.data.startswith(PNG_SIGNATURE)
