# Automated Software Testing with Pytest (Offline IoT Testing)

## 1. Core Principles

- **Zero external dependencies:** Tests must NOT require a live MQTT broker, live MySQL server, or internet access.
- **Deterministic fixtures:** Load fixed sample payloads from `tests/sample_payloads.json`.
- **Isolated storage:** Use a temporary SQLite database (or in-memory database double) in `conftest.py` so every test starts with a clean database.
- **Flask test client:** Call `create_app(..., start_mqtt=False)` and use `app.test_client()` to test HTML, JSON API, and PNG chart endpoints.

## 2. Required Test Coverage (Task 5 — Minimum 10 Meaningful Tests)

1. Valid MQTT JSON payload parsing for all 12 telemetry fields and 5 shared metadata fields.
2. Correct device identification (`field01`, `field02`, `field03`) from topic and `device_id`.
3. Rejection of malformed JSON, invalid UTF-8, `NaN`/`Infinity`, wrong data types, out-of-range values, and missing fields.
4. Safe handling of unsupported MQTT topics (e.g., `group01/industrial/machine01`) without crashing.
5. Sensor data storage and retrieval by device and time range.
6. Duplicate record prevention using `(topic, run_id, sequence)`.
7. Group 3 analytics: average soil moisture across fields and estimated irrigation water usage from `flow_l_min` and elapsed time.
8. Group 3 alarm rules: `dry_soil`, `low_tank`, `abnormal_ph` (both acidic and alkaline) and no false alarms for normal readings.
9. Flask application availability (`GET /`, `GET /health`) when no sensor data is available.
10. JSON API responses (`/api/status`, `/api/fields`, `/api/analytics`, `/api/events`) and Matplotlib PNG chart endpoints (`/api/charts/moisture`, `/api/charts/irrigation`).

## 3. Running Pytest

```powershell
python -m pytest -v
python -m pytest -q -p no:cacheprovider
```
