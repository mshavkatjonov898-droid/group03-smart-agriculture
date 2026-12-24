"""Offline tests for telemetry storage, retrieval, and duplicate prevention."""

from __future__ import annotations

import json

from app.models import parse_telemetry_payload


def test_save_and_retrieve_readings_by_device(db_manager, sample_payloads):
    s1 = sample_payloads["field01_normal"]
    s2 = sample_payloads["field02_dry_soil"]

    r1 = parse_telemetry_payload(s1["topic"], json.dumps(s1["payload"]))
    r2 = parse_telemetry_payload(s2["topic"], json.dumps(s2["payload"]))

    assert db_manager.save_reading(r1) is True
    assert db_manager.save_reading(r2) is True

    field01_rows = db_manager.get_readings(device_id="field01")
    assert len(field01_rows) == 1
    assert field01_rows[0].device_id == "field01"
    assert field01_rows[0].soil_moisture_percent == 48.0

    all_rows = db_manager.get_readings()
    assert len(all_rows) == 2


def test_duplicate_record_rejected_by_topic_run_id_sequence(db_manager, sample_payloads):
    sample = sample_payloads["field01_normal"]
    reading = parse_telemetry_payload(sample["topic"], json.dumps(sample["payload"]))

    assert db_manager.save_reading(reading) is True
    # Identical (topic, run_id, sequence) must be ignored as duplicate
    assert db_manager.save_reading(reading) is False

    rows = db_manager.get_readings(device_id="field01")
    assert len(rows) == 1


def test_get_latest_readings_returns_newest_per_field(db_manager, sample_payloads):
    r1 = parse_telemetry_payload(
        sample_payloads["field01_normal"]["topic"],
        json.dumps(sample_payloads["field01_normal"]["payload"]),
    )
    r2 = parse_telemetry_payload(
        sample_payloads["field01_normal_next"]["topic"],
        json.dumps(sample_payloads["field01_normal_next"]["payload"]),
    )
    db_manager.save_reading(r1)
    db_manager.save_reading(r2)

    latest = db_manager.get_latest_readings()
    assert "field01" in latest
    assert latest["field01"].sequence == 2
    assert latest["field01"].soil_moisture_percent == 50.0


def test_save_and_retrieve_alert_events(db_manager):
    event = {
        "device_id": "field02",
        "topic": "group03/agriculture/field02",
        "run_id": "1e1b92f95e8d4b2885e6f2a3223d1fb0",
        "sequence": 1,
        "event_type": "dry_soil",
        "severity": "warning",
        "metric_name": "soil_moisture_percent",
        "metric_value": 18.5,
        "threshold_value": 30.0,
        "message": "Dry soil detected on field02: 18.5% < 30.0%",
        "recorded_at": "2026-12-24T12:48:30Z",
    }

    assert db_manager.save_event(event) is True
    # Duplicate alert event should not insert twice
    assert db_manager.save_event(event) is False

    events = db_manager.get_events(device_id="field02", limit=10)
    assert len(events) == 1
    assert events[0]["event_type"] == "dry_soil"
    assert events[0]["device_id"] == "field02"
