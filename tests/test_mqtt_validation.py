"""Offline tests for MQTT payload validation, device identification, and topic handling."""

from __future__ import annotations

import json

import pytest

from app.config import TELEMETRY_FIELDS
from app.models import (
    PayloadValidationError,
    extract_device_id,
    parse_telemetry_payload,
)


def test_extract_device_id_valid_and_unsupported():
    assert extract_device_id("group03/agriculture/field01") == "field01"
    assert extract_device_id("group03/agriculture/field02") == "field02"
    assert extract_device_id("group03/agriculture/field03") == "field03"

    # Unsupported groups / unknown devices must return None
    assert extract_device_id("group01/industrial/machine01") is None
    assert extract_device_id("group03/agriculture/field99") is None
    assert extract_device_id("group03/other/sensor01") is None


def test_parse_valid_12_field_payload_and_metadata(sample_payloads):
    sample = sample_payloads["field01_normal"]
    raw = json.dumps(sample["payload"]).encode("utf-8")

    reading = parse_telemetry_payload(sample["topic"], raw)

    assert reading.device_id == "field01"
    assert reading.topic == "group03/agriculture/field01"
    assert reading.run_id == "1e1b92f95e8d4b2885e6f2a3223d1fb0"
    assert reading.sequence == 1
    assert reading.synthetic is True

    reading_dict = reading.to_dict()
    for field_name in TELEMETRY_FIELDS:
        assert field_name in reading_dict

    assert reading.soil_moisture_percent == pytest.approx(48.0)
    assert reading.soil_ph == pytest.approx(6.5)
    assert reading.irrigation_active is True
    assert reading.light_lux == pytest.approx(12925.14)


def test_parse_nested_telemetry_payload(sample_payloads):
    sample = sample_payloads["field01_nested_telemetry"]
    raw = json.dumps(sample["payload"])

    reading = parse_telemetry_payload(sample["topic"], raw)

    assert reading.device_id == "field01"
    assert reading.sequence == 3
    assert reading.soil_moisture_percent == pytest.approx(52.0)
    assert reading.wind_speed_m_s == pytest.approx(2.0)


def test_reject_missing_fields_invalid_json_and_nan(sample_payloads):
    missing = sample_payloads["invalid_missing_field"]
    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload(missing["topic"], json.dumps(missing["payload"]))

    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload("group03/agriculture/field01", b"{broken json")

    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload("group03/agriculture/field01", b"\xff\xfe\xfd")

    nan_payload = dict(sample_payloads["field01_normal"]["payload"])
    nan_raw = json.dumps(nan_payload).replace("48.0", "NaN")
    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload("group03/agriculture/field01", nan_raw)


def test_reject_out_of_range_and_type_errors(sample_payloads):
    out_of_range = sample_payloads["invalid_out_of_range"]
    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload(out_of_range["topic"], json.dumps(out_of_range["payload"]))

    bool_num = sample_payloads["invalid_bool_as_number"]
    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload(bool_num["topic"], json.dumps(bool_num["payload"]))

    mismatch = sample_payloads["invalid_device_mismatch"]
    with pytest.raises(PayloadValidationError):
        parse_telemetry_payload(mismatch["topic"], json.dumps(mismatch["payload"]))


def test_mqtt_service_handles_unsupported_and_malformed_without_crashing(
    mqtt_service, sample_payloads
):
    # Unsupported topic
    res_unsupported = mqtt_service.handle_message(
        "group01/industrial/machine01",
        json.dumps({"temp": 55.0}).encode("utf-8"),
    )
    assert res_unsupported["status"] == "unsupported"

    # Malformed payload on valid topic
    res_invalid = mqtt_service.handle_message(
        "group03/agriculture/field01",
        b"not-valid-json",
    )
    assert res_invalid["status"] == "invalid"

    # Valid message must still process cleanly afterwards
    valid = sample_payloads["field01_normal"]
    res_valid = mqtt_service.handle_message(
        valid["topic"],
        json.dumps(valid["payload"]).encode("utf-8"),
    )
    assert res_valid["status"] == "ok"
    assert res_valid["device_id"] == "field01"

    status = mqtt_service.get_status()
    assert status["messages_unsupported"] >= 1
    assert status["messages_invalid"] >= 1
    assert status["messages_valid"] >= 1


def test_mqtt_service_configures_tls_for_8883_broker(test_config, db_manager, analytics_engine):
    from tests.conftest import FakeMQTTClient
    from app.mqtt_client import MQTTService

    test_config.mqtt_enabled = True
    test_config.mqtt_host = "mqtt.digi2t.uz"
    test_config.mqtt_port = 8883
    test_config.mqtt_use_tls = True

    svc = MQTTService(
        config=test_config,
        db=db_manager,
        analytics=analytics_engine,
        client_factory=FakeMQTTClient,
    )
    svc.start()
    try:
        assert svc._client is not None
        assert svc._client.tls_configured is True
        assert svc._client.connected_to == ("mqtt.digi2t.uz", 8883, 60)
        assert svc.get_status()["use_tls"] is True
    finally:
        svc.stop()
