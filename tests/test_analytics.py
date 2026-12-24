"""Offline tests for Group 3 Smart Agriculture analytics and configurable alarm rules."""

from __future__ import annotations

import json

import pytest

from app.models import parse_telemetry_payload


def test_normal_reading_produces_no_alerts(analytics_engine, sample_payloads):
    sample = sample_payloads["field01_normal"]
    reading = parse_telemetry_payload(sample["topic"], json.dumps(sample["payload"]))

    alerts = analytics_engine.evaluate_alerts(reading)
    assert alerts == []


def test_detect_dry_soil_alert(analytics_engine, sample_payloads):
    sample = sample_payloads["field02_dry_soil"]
    reading = parse_telemetry_payload(sample["topic"], json.dumps(sample["payload"]))

    alerts = analytics_engine.evaluate_alerts(reading)
    event_types = {a.event_type for a in alerts}
    assert "dry_soil" in event_types


def test_detect_low_tank_and_abnormal_ph_alerts(analytics_engine, sample_payloads):
    # Low tank (12% < 20%) and alkaline pH (8.4 > 7.5)
    alkaline = sample_payloads["field03_low_tank_and_alkaline_ph"]
    r_alk = parse_telemetry_payload(alkaline["topic"], json.dumps(alkaline["payload"]))
    alerts_alk = analytics_engine.evaluate_alerts(r_alk)
    types_alk = {a.event_type for a in alerts_alk}
    assert "low_tank" in types_alk
    assert "abnormal_ph" in types_alk

    # Acidic pH (4.8 < 5.5)
    acidic = sample_payloads["field02_acidic_ph"]
    r_acid = parse_telemetry_payload(acidic["topic"], json.dumps(acidic["payload"]))
    alerts_acid = analytics_engine.evaluate_alerts(r_acid)
    types_acid = {a.event_type for a in alerts_acid}
    assert "abnormal_ph" in types_acid


def test_calculate_average_soil_moisture_across_fields(analytics_engine, sample_payloads):
    r1 = parse_telemetry_payload(
        sample_payloads["field01_normal"]["topic"],
        json.dumps(sample_payloads["field01_normal"]["payload"]),
    )
    r2 = parse_telemetry_payload(
        sample_payloads["field02_dry_soil"]["topic"],
        json.dumps(sample_payloads["field02_dry_soil"]["payload"]),
    )
    r3 = parse_telemetry_payload(
        sample_payloads["field03_low_tank_and_alkaline_ph"]["topic"],
        json.dumps(sample_payloads["field03_low_tank_and_alkaline_ph"]["payload"]),
    )

    avg = analytics_engine.calculate_average_moisture([r1, r2, r3])
    expected = round((48.0 + 18.5 + 42.0) / 3.0, 2)
    assert avg == pytest.approx(expected, abs=0.01)
    assert analytics_engine.calculate_average_moisture([]) is None


def test_estimate_irrigation_water_usage_from_flow_and_time(analytics_engine, sample_payloads):
    r1 = parse_telemetry_payload(
        sample_payloads["field01_normal"]["topic"],
        json.dumps(sample_payloads["field01_normal"]["payload"]),
    )
    r2 = parse_telemetry_payload(
        sample_payloads["field01_normal_next"]["topic"],
        json.dumps(sample_payloads["field01_normal_next"]["payload"]),
    )
    # 12.0 L/min for 60 seconds (1 minute) => 12.0 liters
    liters = analytics_engine.estimate_water_usage_liters([r1, r2])
    assert liters == pytest.approx(12.0, abs=0.05)
