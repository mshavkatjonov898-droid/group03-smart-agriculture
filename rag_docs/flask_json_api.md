# Flask Web Application & JSON API Development Guide

## 1. Application Factory Pattern

Structure the Flask app with an application factory `create_app(...)` in `app/__init__.py` so tests can create isolated instances with mock/in-memory dependencies without connecting to a live MQTT broker or MySQL server:

```python
from flask import Flask

def create_app(config=None, db=None, mqtt_service=None, analytics=None, start_mqtt=False):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    # attach services to app.extensions or app attributes
    register_routes(app)
    return app
```

## 2. Required Endpoints for Group 3 Smart Agriculture

| Method & Route | Purpose | Response Type |
|---|---|---|
| `GET /` | Real-time dashboard HTML page | `text/html` |
| `GET /health` | Health check for Docker & Jenkins (must succeed without live MQTT) | `application/json` `{"status": "ok"}` |
| `GET /api/status` | MQTT connection state, broker info, counters, last update, errors | `application/json` |
| `GET /api/fields` | Latest readings for all 3 fields (all 12 telemetry fields + metadata + `stale` + `age_seconds`) | `application/json` |
| `GET /api/fields/<device_id>` | Detailed latest reading + recent history for one field (`404` JSON if unknown) | `application/json` |
| `GET /api/analytics` | Cross-field average moisture, estimated irrigation water usage, per-field comparison | `application/json` |
| `GET /api/events` | Abnormal condition event history (dry-soil, low-tank, abnormal pH), filterable by `device` and `limit` | `application/json` |
| `GET /api/charts/moisture` | Matplotlib PNG chart of soil moisture & temperature (`?device=all&minutes=60`) | `image/png` |
| `GET /api/charts/irrigation` | Matplotlib PNG chart of water tank level, flow rate & soil pH (`?device=all&minutes=60`) | `image/png` |

## 3. JSON API Best Practices

- Use `flask.jsonify(...)` for all API endpoints.
- Return `400` JSON on invalid query parameters and `404` JSON for unknown `device_id`.
- Always return valid JSON even when no sensor data has arrived yet (empty lists / `null` fields, never HTTP 500).
- For binary PNG charts, use `flask.Response(png_bytes, mimetype="image/png")` with `Cache-Control: no-store`.

## 4. Real-Time Dashboard Updates (No Page Refresh)

- Use vanilla JavaScript `fetch()` on a `setInterval(..., 1500)` timer in `app/static/dashboard.js`.
- Poll `/api/status`, `/api/fields`, `/api/analytics`, and `/api/events`.
- Refresh chart `<img>` tags by updating query params (`device`, `minutes`, and cache-buster `_t=Date.now()`).
- Display MQTT connection badge (`connected`, `reconnecting`, `disconnected`), last update time, stale-data highlight, and a clear empty-state message when no telemetry has arrived yet.
