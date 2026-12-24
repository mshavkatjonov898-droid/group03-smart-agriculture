# MySQL Database Integration & Matplotlib Visualization Guide

## 1. MySQL Integration (`mysql-connector-python`)

### Schema & Duplicate Prevention
The `telemetry_readings` table enforces deduplication via a composite unique key:

```sql
UNIQUE KEY uq_telemetry_dedup (topic, run_id, sequence)
```

Use `INSERT IGNORE INTO telemetry_readings (...) VALUES (...)` (or handle MySQL integrity error `1062` / `IntegrityError`):
- If `cursor.rowcount == 1`: new record inserted -> return `True`.
- If `cursor.rowcount == 0` (or duplicate key error): duplicate ignored -> return `False`.

### Parameterized Queries Only
Never interpolate user or MQTT input directly into SQL strings. Always use `%s` placeholders (for MySQL) or `?` (if running SQLite in offline tests):

```python
cursor.execute(
    "SELECT * FROM telemetry_readings WHERE device_id = %s AND recorded_at >= %s ORDER BY recorded_at ASC",
    (device_id, since_dt),
)
```

### Graceful Degradation When MySQL Is Unavailable
- Database errors during startup or runtime should be logged and surfaced in status/diagnostics rather than crashing the entire Flask process when `/health` is queried.
- Support dependency injection in `DatabaseManager` so automated Pytest tests can run completely offline with an isolated SQLite database (or test double) without requiring a live MySQL server.

---

## 2. Matplotlib Headless Historical Charts

### Thread-Safe Object-Oriented Rendering

```python
import io
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import matplotlib.dates as mdates

def render_chart(series_by_device) -> bytes:
    fig = Figure(figsize=(8, 4), dpi=100)
    ax = fig.add_subplot(1, 1, 1)

    if not any(series_by_device.values()):
        ax.text(0.5, 0.5, "No historical data available", ha="center", va="center")
        ax.set_axis_off()
    else:
        for device_id, points in series_by_device.items():
            times = [p[0] for p in points]
            values = [p[1] for p in points]
            ax.plot(times, values, marker="o", markersize=3, label=device_id)
        ax.legend()
        ax.grid(True, alpha=0.3)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
        fig.autofmt_xdate()

    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    return buf.getvalue()
```

### Required Group 3 Historical Charts (Minimum 2)
1. **Soil Moisture & Temperature Chart (`/api/charts/moisture`):** Plots `soil_moisture_percent` (with a dashed horizontal line at `DRY_SOIL_THRESHOLD_PCT`) and/or `soil_temperature_c` for the selected `device` (`all`, `field01`, `field02`, `field03`) and time range (`minutes`, e.g., `15`, `60`, `360`, `1440`).
2. **Water Tank Level, Flow & Soil pH Chart (`/api/charts/irrigation`):** Dual-panel or dual-axis plot showing `tank_level_percent` (with `LOW_TANK_THRESHOLD_PCT` line) / `flow_l_min` and `soil_ph` (with `SOIL_PH_MIN` and `SOIL_PH_MAX` band) for the selected `device` and `minutes`.
