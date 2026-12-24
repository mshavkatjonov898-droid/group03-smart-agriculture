# Concurrent Execution and Thread Safety in Python

## 1. Why Thread Safety Matters Here

In a Flask + Paho MQTT application, at least two threads access shared state concurrently:
1. **Paho MQTT background thread** (`client.loop_start()`): receives messages, validates JSON, updates in-memory latest readings/status, and writes readings/events to MySQL.
2. **Flask HTTP request threads**: read latest field states, connection status, analytics, and chart data when the browser polls JSON APIs.

Without synchronization, reading a dictionary while another thread mutates it can raise `RuntimeError: dictionary changed size during iteration` or produce inconsistent snapshots.

## 2. Using `threading.RLock`

Protect all reads and writes to shared state with `threading.RLock()`:

```python
import threading

class ThreadSafeFieldStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._latest = {}

    def update(self, device_id: str, reading: dict) -> None:
        with self._lock:
            self._latest[device_id] = dict(reading)

    def snapshot(self) -> dict:
        with self._lock:
            return {k: dict(v) for k, v in self._latest.items()}
```

Always return **copies** from locked readers so callers cannot mutate internal state outside the lock.

## 3. Database Connections Across Threads

- `mysql.connector` connections are **not** safe to share concurrently across threads without locking or connection pooling.
- Either acquire a dedicated connection per operation from `mysql.connector.pooling.MySQLConnectionPool` or guard a shared connection/SQLite test connection with a `threading.RLock`.

## 4. Matplotlib Thread Safety

- Matplotlib's `pyplot` global state is not thread-safe.
- Always configure the headless backend `matplotlib.use("Agg")` at import time and use the **Object-Oriented Figure API** (`from matplotlib.figure import Figure` and `FigureCanvasAgg(fig)`) rather than `plt.plot(...)`!
- Using `Figure()` directly creates an independent figure object per HTTP request with zero global state races and no memory leaks.
