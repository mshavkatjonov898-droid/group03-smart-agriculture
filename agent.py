"""RAG-enabled Python Coding Agent — adapted for Group 3: Smart Agriculture and Irrigation.

Adapted from the base Arduino IoT RAG Coding Agent to support:
  - Group 3 MQTT subscription (`group03/#`) and 3 simulated fields (field01..03)
  - 12 agriculture telemetry fields + 5 shared metadata fields
  - MySQL persistence with deduplication (topic, run_id, sequence)
  - Matplotlib historical charts, Flask JSON APIs, and offline Pytest validation
  - Staged Ollama + Aider code generation, self-correction, and human-approved Git push

Usage
  python agent.py --index                    rebuild RAG knowledge base (local rag_docs + web)
  python agent.py --index --local-only       rebuild RAG knowledge base from rag_docs/ only (fast/offline)
  python agent.py --retrieve "question"      demonstrate RAG retrieval
  python agent.py --prompts                  list predefined Group-3 development prompts
  python agent.py --check                    run dependency check + syntax + pytest + smoke test
  python agent.py --prompt models --bootstrap --allow-dirty
                                             generate a module from stub using Ollama + Aider
  python agent.py                            interactive development session
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import requests
from bs4 import BeautifulSoup

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


# --- Configuration: Ollama models ---

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
CODING_MODEL = os.getenv("CODING_MODEL", "ollama_chat/qwen2.5-coder:7b")

# --- Configuration: RAG knowledge base ---

DATABASE = Path("knowledge.json")
CONTEXT = Path("rag_context.md")
RAG_DOCS_DIR = Path("rag_docs")

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200
TOP_K = 5
MAX_ATTEMPTS = 3

LOCAL_DOCS = {
    "MQTT communication using Python (Paho MQTT)": [
        RAG_DOCS_DIR / "paho_mqtt.md",
    ],
    "Flask web application development and JSON APIs": [
        RAG_DOCS_DIR / "flask_json_api.md",
    ],
    "JSON data processing and Group 3 MQTT data dictionary": [
        RAG_DOCS_DIR / "group03_data_dictionary.md",
    ],
    "Concurrent execution and thread safety": [
        RAG_DOCS_DIR / "threading_safety.md",
    ],
    "MySQL database integration and Matplotlib data visualization": [
        RAG_DOCS_DIR / "mysql_matplotlib.md",
    ],
    "Automated software testing using Pytest": [
        RAG_DOCS_DIR / "pytest_guide.md",
    ],
}

WEB_DOCUMENTATION = {
    "MQTT communication using Python (Paho MQTT)": [
        "https://pypi.org/project/paho-mqtt/",
        "https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html",
    ],
    "Flask web application development and JSON APIs": [
        "https://flask.palletsprojects.com/en/stable/quickstart/",
        "https://flask.palletsprojects.com/en/stable/patterns/appfactories/",
    ],
    "JSON data processing and Group 3 MQTT data dictionary": [
        "https://docs.python.org/3.12/library/json.html",
    ],
    "Concurrent execution and thread safety": [
        "https://docs.python.org/3.12/library/threading.html",
        "https://docs.python.org/3.12/library/queue.html",
    ],
    "MySQL database integration and Matplotlib data visualization": [
        "https://dev.mysql.com/doc/connector-python/en/connector-python-example-connecting.html",
        "https://matplotlib.org/stable/gallery/user_interfaces/web_application_server_sgskip.html",
    ],
    "Automated software testing using Pytest": [
        "https://flask.palletsprojects.com/en/stable/testing/",
        "https://docs.pytest.org/en/stable/how-to/fixtures.html",
    ],
}

# --- Configuration: Group 3 MQTT parameters (env-configurable, never commit secrets) ---

MQTT_HOST = os.getenv("MQTT_HOST", "mqtt.digi2t.uz")
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
MQTT_USE_TLS = os.getenv("MQTT_USE_TLS", "true").strip().lower() in {"1", "true", "yes", "on"}
MQTT_TOPIC_PREFIX = os.getenv("MQTT_TOPIC_PREFIX", "group03/#")
MQTT_DEVICE_TOPICS = [
    "group03/agriculture/field01",
    "group03/agriculture/field02",
    "group03/agriculture/field03",
]

# --- Configuration: Application source files & read-only references ---

APP_FILES = [
    "app/__init__.py",
    "app/models.py",
    "app/database.py",
    "app/analytics.py",
    "app/mqtt_client.py",
    "app/charts.py",
    "app/routes.py",
    "app/templates/index.html",
    "app/static/style.css",
    "app/static/dashboard.js",
]

READ_ONLY_FILES = [
    "app/config.py",
    "db/init.sql",
    "rag_docs/group03_data_dictionary.md",
    "tests/sample_payloads.json",
    "tests/conftest.py",
    "tests/test_mqtt_validation.py",
    "tests/test_database.py",
    "tests/test_analytics.py",
    "tests/test_routes_api.py",
]

PYTHON_FILES = [
    "main.py",
    "app/__init__.py",
    "app/config.py",
    "app/models.py",
    "app/database.py",
    "app/analytics.py",
    "app/mqtt_client.py",
    "app/charts.py",
    "app/routes.py",
    "tests/conftest.py",
    "tests/test_mqtt_validation.py",
    "tests/test_database.py",
    "tests/test_analytics.py",
    "tests/test_routes_api.py",
]

# --- Configuration: Dependencies (requirement name -> importable module) ---

REQUIREMENT_FILES = ["requirements.txt"]
DEPENDENCIES = {
    "Flask": "flask",
    "paho-mqtt": "paho.mqtt",
    "mysql-connector-python": "mysql.connector",
    "matplotlib": "matplotlib",
    "python-dotenv": "dotenv",
    "pytest": "pytest",
}

# --- Configuration: Automated testing commands ---

SMOKE_TEST = (
    "from app import create_app; "
    "from app.config import AppConfig; "
    "cfg = AppConfig(db_backend='sqlite', sqlite_path=':memory:', mqtt_enabled=False); "
    "c = create_app(config=cfg, start_mqtt=False).test_client(); "
    "assert c.get('/').status_code == 200; "
    "assert c.get('/health').get_json()['status'] == 'ok'; "
    "assert 'fields' in c.get('/api/fields').get_json(); "
    "print('Smoke test passed')"
)

# --- Configuration: Predefined Group 3 Development Prompts (Task 3 & Task 4) ---

DEVELOPMENT_PROMPTS = [
    {
        "id": "models",
        "title": "Step 1 — Implement OOP telemetry models and JSON validation (app/models.py)",
        "target_files": ["app/models.py"],
        "read_files": [
            "app/config.py",
            "rag_docs/group03_data_dictionary.md",
            "tests/sample_payloads.json",
            "tests/test_mqtt_validation.py",
        ],
        "pytest_targets": [
            "tests/test_mqtt_validation.py",
            "-k",
            "not mqtt_service",
        ],
        "run_smoke": False,
        "prompt": (
            "Implement app/models.py for Group 3 Smart Agriculture and Irrigation. "
            "Import ALLOWED_TOPICS, TELEMETRY_SPECS, METADATA_FIELDS, DEVICE_META from app.config. "
            "Implement extract_device_id(topic), TelemetryReading.to_dict(), FieldState.to_api_dict(), "
            "and parse_telemetry_payload(topic, raw_payload). "
            "Validate UTF-8 decoding, strict JSON parsing (reject NaN/Infinity via math.isfinite), "
            "flat JSON and nested {'telemetry': {...}} payloads, all 5 shared metadata fields "
            "(device_id matching topic, ISO-8601 UTC timestamp parsed to timezone-aware datetime, "
            "non-empty run_id, positive int sequence rejecting bool, bool synthetic), "
            "and all 12 telemetry fields against TELEMETRY_SPECS (rejecting bool for numeric fields, "
            "enforcing min/max ranges). Raise PayloadValidationError on any violation."
        ),
    },
    {
        "id": "database",
        "title": "Step 2 — Implement MySQL/SQLite persistence with deduplication (app/database.py)",
        "target_files": ["app/database.py"],
        "read_files": [
            "app/config.py",
            "app/models.py",
            "db/init.sql",
            "tests/test_database.py",
        ],
        "pytest_targets": ["tests/test_database.py"],
        "run_smoke": False,
        "prompt": (
            "Implement DatabaseManager in app/database.py with thread safety (threading.RLock). "
            "Support config.db_backend == 'sqlite' (using built-in sqlite3 for offline tests) and "
            "config.db_backend == 'mysql' (using mysql.connector with graceful error handling if MySQL is offline). "
            "Implement initialize(), save_reading(reading) -> bool, get_readings(device_id=None, since=None, limit=500), "
            "get_latest_readings(), save_event(event) -> bool, get_events(device_id=None, limit=100), and close(). "
            "Enforce duplicate prevention via UNIQUE(topic, run_id, sequence) on telemetry_readings "
            "and UNIQUE(topic, run_id, sequence, event_type) on alert_events, returning False on duplicate."
        ),
    },
    {
        "id": "analytics",
        "title": "Step 3 — Implement Group 3 indicators and anomaly alerts (app/analytics.py)",
        "target_files": ["app/analytics.py"],
        "read_files": [
            "app/config.py",
            "app/models.py",
            "rag_docs/group03_data_dictionary.md",
            "tests/test_analytics.py",
        ],
        "pytest_targets": ["tests/test_analytics.py"],
        "run_smoke": False,
        "prompt": (
            "Implement AlertEvent.to_dict() and AgricultureAnalytics in app/analytics.py. "
            "In evaluate_alerts(reading), detect configurable threshold violations from self.config: "
            "dry_soil (soil_moisture_percent < dry_soil_threshold_pct), "
            "low_tank (tank_level_percent < low_tank_threshold_pct), and "
            "abnormal_ph (soil_ph < soil_ph_min or soil_ph > soil_ph_max). "
            "Implement calculate_average_moisture(readings), estimate_water_usage_liters(readings) "
            "integrating flow_l_min over elapsed seconds between chronological readings (ignoring gaps > 300s), "
            "and build_summary(latest_by_device, history_by_device) returning avg_soil_moisture_pct, "
            "total_estimated_water_liters, active_irrigation_fields, per_field comparison, and thresholds."
        ),
    },
    {
        "id": "mqtt",
        "title": "Step 4 — Implement thread-safe Paho MQTT 2.x client (app/mqtt_client.py)",
        "target_files": ["app/mqtt_client.py"],
        "read_files": [
            "app/config.py",
            "app/models.py",
            "app/database.py",
            "app/analytics.py",
            "tests/conftest.py",
            "tests/test_mqtt_validation.py",
        ],
        "pytest_targets": ["tests/test_mqtt_validation.py"],
        "run_smoke": False,
        "prompt": (
            "Implement MQTTService in app/mqtt_client.py using paho-mqtt 2.x (CallbackAPIVersion.VERSION2) "
            "and optional injected client_factory for offline tests. "
            "Subscribe to {TOPIC_PREFIX} ({DEVICE_TOPICS}), configure connect_async(), reconnect_delay_set(), "
            "and loop_start() so the app recovers from temporary broker interruptions and runs without a live broker. "
            "Protect all shared state with threading.RLock. "
            "Implement handle_message(topic, payload) so it never raises: count unsupported topics as messages_unsupported, "
            "malformed payloads as messages_invalid (recording recent errors), duplicates as messages_duplicate, "
            "store valid readings in db, evaluate & persist alerts via analytics/db, and update per-field state. "
            "Implement get_status(), get_fields_snapshot(), and get_field_history(device_id, limit)."
        ),
    },
    {
        "id": "charts",
        "title": "Step 5 — Implement thread-safe Matplotlib historical charts (app/charts.py)",
        "target_files": ["app/charts.py"],
        "read_files": [
            "app/config.py",
            "app/models.py",
            "rag_docs/mysql_matplotlib.md",
            "tests/test_routes_api.py",
        ],
        "pytest_targets": ["tests/test_mqtt_validation.py", "tests/test_database.py", "tests/test_analytics.py"],
        "run_smoke": False,
        "prompt": (
            "Implement ChartGenerator in app/charts.py using Matplotlib's headless Agg backend and "
            "thread-safe object-oriented Figure + FigureCanvasAgg API (do not use global pyplot state). "
            "Implement generate_moisture_chart(readings_by_device, device_filter='all', minutes=60) -> bytes "
            "plotting soil_moisture_percent and soil_temperature_c with a DRY_SOIL_THRESHOLD_PCT reference line, and "
            "generate_irrigation_chart(readings_by_device, device_filter='all', minutes=60) -> bytes "
            "plotting tank_level_percent, flow_l_min, and soil_ph with LOW_TANK_THRESHOLD_PCT and SOIL_PH_MIN/MAX lines. "
            "Both methods must return valid PNG bytes even when no historical data is available."
        ),
    },
    {
        "id": "web",
        "title": "Step 6 — Implement Flask factory and JSON/Chart routes (app/__init__.py, app/routes.py)",
        "target_files": ["app/__init__.py", "app/routes.py"],
        "read_files": [
            "app/config.py",
            "app/models.py",
            "app/database.py",
            "app/analytics.py",
            "app/mqtt_client.py",
            "app/charts.py",
            "tests/conftest.py",
            "tests/test_routes_api.py",
        ],
        "pytest_targets": ["tests/"],
        "run_smoke": True,
        "prompt": (
            "Implement create_app(...) in app/__init__.py and register_routes(app) in app/routes.py. "
            "Wire config, DatabaseManager, AgricultureAnalytics, ChartGenerator, and MQTTService into app.extensions. "
            "Implement routes: GET / (render index.html), GET /health (200 JSON {'status': 'ok'}), "
            "GET /api/status (MQTT status, counters, thresholds), GET /api/fields (all 3 fields with 12 telemetry fields, "
            "age_seconds, stale), GET /api/fields/<device_id> (single field + history or 404 JSON), "
            "GET /api/analytics (average moisture, estimated irrigation water usage, field comparison), "
            "GET /api/events (?device=&limit=), GET /api/charts/moisture (?device=all&minutes=60 PNG), "
            "and GET /api/charts/irrigation (?device=all&minutes=60 PNG). Never crash when no data is available."
        ),
    },
    {
        "id": "frontend",
        "title": "Step 7 — Build real-time Smart Agriculture dashboard UI (templates & static)",
        "target_files": [
            "app/templates/index.html",
            "app/static/style.css",
            "app/static/dashboard.js",
        ],
        "read_files": [
            "app/config.py",
            "app/routes.py",
            "rag_docs/flask_json_api.md",
            "rag_docs/group03_data_dictionary.md",
        ],
        "pytest_targets": ["tests/"],
        "run_smoke": True,
        "prompt": (
            "Build a clean, responsive real-time Smart Agriculture & Irrigation web dashboard in "
            "app/templates/index.html, app/static/style.css, and app/static/dashboard.js (vanilla JS, no external CDN). "
            "Display: (1) header with MQTT connection status badge (green/amber/red) and last update timestamp; "
            "(2) KPI summary cards for average soil moisture, total estimated irrigation water usage (L), and active fields; "
            "(3) three side-by-side field cards (field01, field02, field03) showing all 12 telemetry fields with units, "
            "irrigation status badge, stale/unavailable highlighting, and last reading age; "
            "(4) two Matplotlib historical chart panels (/api/charts/moisture and /api/charts/irrigation) with device selector "
            "(all, field01, field02, field03) and time-range selector (15, 60, 360, 1440 min); "
            "(5) abnormal condition event history table (dry_soil, low_tank, abnormal_ph). "
            "Poll JSON endpoints with fetch() every 2 seconds without refreshing the page."
        ),
    },
    {
        "id": "build-all",
        "title": "Full Build — Implement entire Group 3 Flask IoT application (for larger models)",
        "target_files": APP_FILES,
        "read_files": READ_ONLY_FILES,
        "pytest_targets": ["tests/"],
        "run_smoke": True,
        "prompt": (
            "Implement the complete Group 3 Smart Agriculture and Irrigation Flask IoT monitoring dashboard "
            "across all app/ modules, templates, and static files. Subscribe to {TOPIC_PREFIX} ({DEVICE_TOPICS}), "
            "validate 5 shared metadata fields and 12 telemetry fields, persist readings/events in MySQL (and SQLite "
            "for tests) with deduplication on (topic, run_id, sequence), compute average moisture and estimated "
            "irrigation water usage, detect dry_soil/low_tank/abnormal_ph alerts using configurable thresholds from "
            "app/config.py, serve two thread-safe Matplotlib PNG charts with device and time-range selection, "
            "and update the dashboard in real time without page refresh."
        ),
    },
]

# --- Configuration: Git publication ---

GIT_REMOTE = os.getenv("GIT_REMOTE", "origin")
GIT_BRANCH = os.getenv("GIT_BRANCH", "main")
PUBLISH_FILES = APP_FILES

os.chdir(Path(__file__).resolve().parent)
os.environ["OLLAMA_API_BASE"] = OLLAMA_URL


# --- Ollama Embeddings ---

def embed(texts: list[str]) -> list[list[float]]:
    response = requests.post(
        OLLAMA_URL.rstrip("/") + "/api/embed",
        json={"model": EMBED_MODEL, "input": texts},
        timeout=300,
    )
    response.raise_for_status()
    return response.json()["embeddings"]


# --- RAG Knowledge Base Indexing & Retrieval ---

def download_text(url: str) -> str:
    response = requests.get(
        url,
        timeout=60,
        headers={"User-Agent": "Mozilla/5.0 (Group3 RAG coding agent; educational use)"},
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup.select("script, style, nav, header, footer, aside"):
        tag.decompose()

    main = (
        soup.find("main")
        or soup.find(attrs={"role": "main"})
        or soup.find("article")
        or soup.body
    )
    text = main.get_text(" ", strip=True) if main else soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)


def chunk_text(text: str) -> list[str]:
    step = CHUNK_SIZE - CHUNK_OVERLAP
    return [text[i : i + CHUNK_SIZE] for i in range(0, len(text), step) if text[i : i + CHUNK_SIZE].strip()]


def _index_chunks(records: list[dict], category: str, source: str, text: str) -> int:
    chunks = chunk_text(text)
    for start in range(0, len(chunks), 16):
        batch = chunks[start : start + 16]
        vectors = embed(["search_document: " + chunk for chunk in batch])
        for chunk, vector in zip(batch, vectors):
            records.append(
                {
                    "category": category,
                    "source": source,
                    "text": chunk,
                    "embedding": vector,
                }
            )
    return len(chunks)


def build_knowledge(local_only: bool = False) -> None:
    records: list[dict] = []
    failed: list[str] = []

    print("Building Group 3 RAG knowledge base...")
    for category, paths in LOCAL_DOCS.items():
        print("\n== [LOCAL]", category)
        for doc_path in paths:
            if not doc_path.exists():
                print("  WARNING: missing local doc -", doc_path)
                failed.append(str(doc_path))
                continue
            print("Indexing:", doc_path)
            content = doc_path.read_text(encoding="utf-8")
            count = _index_chunks(records, category, str(doc_path), content)
            print("  chunks:", count)

    if not local_only:
        for category, urls in WEB_DOCUMENTATION.items():
            print("\n== [WEB]", category)
            for url in urls:
                print("Downloading:", url)
                try:
                    text = download_text(url)
                    count = _index_chunks(records, category, url, text)
                    print("  chunks:", count)
                except Exception as error:
                    print("  WARNING: skipped -", error)
                    failed.append(url)

    DATABASE.write_text(json.dumps(records), encoding="utf-8")
    print("\nIndexed total chunks:", len(records))
    for category in LOCAL_DOCS:
        count = sum(1 for r in records if r["category"] == category)
        print(f"  {category}: {count}")
    if failed:
        print("Skipped/failed sources:", *failed, sep="\n  ")


def search(task: str, top_k: int = TOP_K) -> list[tuple[float, dict]]:
    records = json.loads(DATABASE.read_text(encoding="utf-8"))
    query = np.array(embed(["search_query: " + task])[0])
    vectors = np.array([record["embedding"] for record in records])

    scores = (vectors @ query) / (
        np.linalg.norm(vectors, axis=1) * np.linalg.norm(query) + 1e-12
    )
    indexes = np.argsort(scores)[-top_k:][::-1]
    return [(float(scores[i]), records[i]) for i in indexes]


def retrieve(task: str) -> None:
    sections = ["# Retrieved Technical Documentation (Group 3 RAG)"]
    for score, record in search(task):
        print(f"Retrieved ({score:.3f}) [{record.get('category', '-')}]: {record['source']}")
        sections.append(
            "Source: "
            + record["source"]
            + "\nCategory: "
            + record.get("category", "-")
            + "\n\n"
            + record["text"]
        )
    CONTEXT.write_text("\n\n---\n\n".join(sections), encoding="utf-8")


def demonstrate_retrieval(question: str) -> None:
    print("Query:", question, "\n")
    for rank, (score, record) in enumerate(search(question), 1):
        print(f"#{rank}  score={score:.3f}  [{record.get('category', '-')}]")
        print("    source:", record["source"])
        print("    " + record["text"][:400].replace("\n", " ") + " ...\n")


# --- Shell & Dependency Utilities ---

def run(command: list[str], show: bool = True) -> tuple[int, str]:
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    output = result.stdout + result.stderr
    if show:
        print(output)
    return result.returncode, output


def is_installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def missing_dependencies() -> list[str]:
    return [name for name, module in DEPENDENCIES.items() if not is_installed(module)]


def check_dependencies() -> bool:
    missing = missing_dependencies()
    if not missing:
        print("Dependencies OK:", ", ".join(DEPENDENCIES))
        return True

    print("Missing dependencies:", ", ".join(missing))
    answer = input("Install them with pip now? (y/n): ")
    if answer.lower() != "y":
        return False

    command = [sys.executable, "-m", "pip", "install"]
    for file in REQUIREMENT_FILES:
        command += ["-r", file]

    code, _ = run(command)
    return code == 0 and not missing_dependencies()


# --- Automated Validation ---

def test_project(pytest_targets: list[str] | None = None, run_smoke: bool = True) -> tuple[int, str]:
    commands: list[tuple[str, list[str]]] = [
        ("Syntax validation", [sys.executable, "-m", "py_compile", *PYTHON_FILES]),
        (
            "Automated tests (Pytest)",
            [sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider", *(pytest_targets or ["tests/"])],
        ),
    ]
    if run_smoke:
        commands.append(("Flask smoke test", [sys.executable, "-c", SMOKE_TEST]))

    for name, command in commands:
        print(f"\n--- {name} ---")
        code, output = run(command)
        if code != 0:
            return code, f"{name} failed:\n{output}"

    return 0, "All checks passed"


# --- Prompt Selection & Context ---

def fill_placeholders(text: str) -> str:
    return (
        text.replace("{MQTT_HOST}", MQTT_HOST)
        .replace("{MQTT_PORT}", str(MQTT_PORT))
        .replace("{TOPIC_PREFIX}", MQTT_TOPIC_PREFIX)
        .replace("{DEVICE_TOPICS}", ", ".join(MQTT_DEVICE_TOPICS))
    )


def choose_task() -> dict | None:
    for idx, arg in enumerate(sys.argv):
        if arg == "--prompt" and idx + 1 < len(sys.argv):
            wanted = sys.argv[idx + 1]
            for item in DEVELOPMENT_PROMPTS:
                if item["id"] == wanted:
                    selected = dict(item)
                    selected["prompt"] = fill_placeholders(item["prompt"])
                    return selected
            print("Unknown prompt id:", wanted)
            return None

    print("\nPredefined Group 3 development prompts:")
    for number, item in enumerate(DEVELOPMENT_PROMPTS, 1):
        print(f"  {number}. [{item['id']}] {item['title']}")

    raw = input("\nEnter development task (or prompt number): ").strip()
    if not raw:
        return None

    if raw.isdigit() and 1 <= int(raw) <= len(DEVELOPMENT_PROMPTS):
        selected = dict(DEVELOPMENT_PROMPTS[int(raw) - 1])
        selected["prompt"] = fill_placeholders(selected["prompt"])
        print("\nSelected prompt:\n" + selected["prompt"])
        return selected

    return {
        "id": "custom",
        "title": raw[:60],
        "prompt": fill_placeholders(raw),
        "target_files": APP_FILES,
        "read_files": READ_ONLY_FILES,
        "pytest_targets": ["tests/"],
        "run_smoke": True,
    }


def project_context() -> str:
    return (
        "\nProject: Group 3 — Smart Agriculture and Irrigation real-time IoT dashboard "
        "(Python, Flask, paho-mqtt 2.x, MySQL/SQLite, Matplotlib)."
        f"\nMQTT broker: {MQTT_HOST}:{MQTT_PORT}"
        f"\nMQTT subscription prefix: {MQTT_TOPIC_PREFIX}"
        f"\nAllowed simulated device topics: {', '.join(MQTT_DEVICE_TOPICS)}"
        "\nImport all settings, field specs, and thresholds from app/config.py — never hard-code credentials."
        "\nProtect shared state accessed by MQTT background thread and Flask threads using threading.RLock."
        "\nKeep the application operational when the MQTT broker or MySQL is unavailable or no data has arrived."
        "\nUse the retrieved RAG documentation and read-only test files as authoritative reference."
        "\nDo not modify tests/ or app/config.py."
    )


# --- Aider Code Generation ---

def _find_aider() -> str:
    found = shutil.which("aider")
    if found:
        return found
    candidate = Path(sys.executable).resolve().parent / "Scripts" / ("aider.exe" if os.name == "nt" else "aider")
    if candidate.exists():
        return str(candidate)
    return "aider"


def generate_code(prompt: str, target_files: list[str], read_files: list[str]) -> int:
    command = [
        _find_aider(),
        "--model",
        CODING_MODEL,
        "--edit-format",
        "whole",
        "--map-tokens",
        "0",
        "--no-analytics",
        "--no-auto-commits",
        "--no-dirty-commits",
        "--no-show-model-warnings",
        "--yes-always",
        "--read",
        str(CONTEXT),
    ]

    for file in read_files:
        if Path(file).exists() and file not in target_files:
            command += ["--read", file]

    command += ["--message", prompt, *target_files]
    return subprocess.run(command).returncode


# --- Human-Approved Git Publication ---

def _find_git() -> str:
    found = shutil.which("git")
    if found:
        return found
    candidate = Path(sys.executable).resolve().parent / "Library" / "bin" / ("git.exe" if os.name == "nt" else "git")
    if candidate.exists():
        return str(candidate)
    return "git"


def publish(task_title: str, files: list[str]) -> None:
    git_bin = _find_git()
    run([git_bin, "diff", "--stat", "--", *files])
    run([git_bin, "diff", "--", *files])

    code, changes = run([git_bin, "status", "--porcelain", "--", *files], show=False)
    if code != 0 or not changes.strip():
        print("No Git changes detected for target files.")
        return

    answer = input(f"\nApprove changes and commit/push to {GIT_REMOTE}/{GIT_BRANCH}? (y/n): ")
    if answer.lower() != "y":
        print("Changes kept locally (not committed/pushed).")
        return

    commands = [
        [git_bin, "add", "--", *files],
        [git_bin, "commit", "-m", "RAG agent (Group 3): " + task_title[:60]],
        [git_bin, "push", GIT_REMOTE, GIT_BRANCH],
    ]
    for command in commands:
        code, _ = run(command)
        if code != 0:
            print("Git operation failed.")
            return

    print("Code pushed successfully. Jenkins will detect the new commit.")


# --- Main Workflow ---

def main() -> None:
    if "--index" in sys.argv:
        build_knowledge(local_only="--local-only" in sys.argv)
        return

    if "--retrieve" in sys.argv:
        pos = sys.argv.index("--retrieve")
        question = " ".join(sys.argv[pos + 1 :]) or input("Query: ")
        if not DATABASE.exists():
            build_knowledge(local_only=True)
        demonstrate_retrieval(question)
        return

    if "--prompts" in sys.argv:
        for item in DEVELOPMENT_PROMPTS:
            print(f"[{item['id']}] {item['title']}")
            print(f"    Files: {', '.join(item['target_files'])}")
            print(f"    Prompt: {fill_placeholders(item['prompt'])}\n")
        return

    if not check_dependencies():
        print("Install the required dependencies before starting.")
        return

    if "--check" in sys.argv:
        code, output = test_project()
        print("\n" + output.splitlines()[0])
        sys.exit(code)

    if "--allow-dirty" not in sys.argv:
        code, status = run([_find_git(), "status", "--porcelain"], show=False)
        if code != 0 or status.strip():
            print("Start with a clean Git working tree (or pass --allow-dirty).")
            return

    if not DATABASE.exists():
        print("RAG knowledge base not found — indexing local rag_docs/ first...")
        build_knowledge(local_only=True)

    bootstrap = "--bootstrap" in sys.argv
    if not bootstrap:
        print("\nChecking existing project before edits...")
        code, output = test_project()
        if code != 0:
            print(output[-2000:])
            print("Fix existing errors before starting (or pass --bootstrap when generating from stubs).")
            return

    selected = choose_task()
    if not selected:
        return

    print("\nRetrieving relevant RAG documentation...")
    retrieve(selected["prompt"])

    prompt = selected["prompt"] + project_context()
    target_files = selected["target_files"]
    read_files = selected["read_files"]
    pytest_targets = selected["pytest_targets"]
    run_smoke = selected["run_smoke"]

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\n=== Attempt {attempt}/{MAX_ATTEMPTS} ({selected['id']}) ===")
        if generate_code(prompt, target_files, read_files) != 0:
            print("Aider execution failed. Ensure Ollama is running and Aider is installed.")
            return

        code, output = test_project(pytest_targets=pytest_targets, run_smoke=run_smoke)
        if code == 0:
            print("\nAll automated checks passed!")
            break

        prompt = (
            selected["prompt"]
            + "\n\nFix the following validation/test errors without modifying tests/ or app/config.py:\n"
            + output[-4000:]
            + project_context()
        )
    else:
        print("Maximum self-correction attempts reached. Changes were NOT pushed.")
        return

    publish(selected["title"], target_files)


if __name__ == "__main__":
    main()
