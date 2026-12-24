/* Group 3 — Smart Agriculture & Irrigation Dashboard Live Updater */

(function () {
  "use strict";

  const POLL_MS = 2000;
  const CHART_REFRESH_MS = 10000;

  let currentThresholds = {
    dry_soil_threshold_pct: 30.0,
    low_tank_threshold_pct: 20.0,
    soil_ph_min: 5.5,
    soil_ph_max: 7.5,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtNum(val, decimals, unit) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) {
      return "--";
    }
    const num = Number(val).toFixed(decimals);
    return unit ? `${num} ${unit}` : num;
  }

  function fmtMetricValue(key, value, specs) {
    if (value === null || value === undefined) return "--";
    const spec = specs[key] || {};
    if (spec.type === "bool") {
      return value ? "ON" : "OFF";
    }
    if (spec.type === "str") {
      return String(value).toUpperCase();
    }
    const decimals = key === "soil_ph" || key === "soil_ec_ms_cm" ? 2 : 1;
    return fmtNum(value, decimals, spec.unit || "");
  }

  function isMetricInAlert(key, val) {
    if (val === null || val === undefined) return false;
    if (key === "soil_moisture_percent") return val < currentThresholds.dry_soil_threshold_pct;
    if (key === "tank_level_percent") return val < currentThresholds.low_tank_threshold_pct;
    if (key === "soil_ph") {
      return val < currentThresholds.soil_ph_min || val > currentThresholds.soil_ph_max;
    }
    return false;
  }

  function updateStatusUI(data) {
    const mqtt = data.mqtt || {};
    const db = data.database || {};
    if (data.thresholds) {
      currentThresholds = data.thresholds;
    }

    const mqttBadge = el("mqtt-badge");
    const status = mqtt.status || "disconnected";
    const tlsLabel = mqtt.use_tls ? " (TLS)" : "";
    mqttBadge.textContent = `MQTT${tlsLabel}: ${status}`;
    mqttBadge.className = "badge " + (
      status === "connected" ? "badge-ok" :
      (status === "connecting" || status === "reconnecting") ? "badge-warn" :
      "badge-err"
    );

    const dbBadge = el("db-badge");
    const dbBackend = db.backend || "db";
    dbBadge.textContent = `DB (${dbBackend}): ${db.connected ? "connected" : "offline"}`;
    dbBadge.className = "badge " + (db.connected ? "badge-ok" : "badge-warn");

    el("last-update").textContent = mqtt.last_message_at || "No messages received yet";
    el("msg-valid").textContent = mqtt.messages_valid ?? 0;
    el("msg-invalid").textContent = mqtt.messages_invalid ?? 0;
    el("msg-unsupported").textContent = mqtt.messages_unsupported ?? 0;
    el("msg-dup").textContent = mqtt.messages_duplicate ?? 0;

    el("kpi-moisture-sub").textContent =
      `Dry-soil threshold: < ${currentThresholds.dry_soil_threshold_pct.toFixed(1)}%`;
    el("kpi-thresholds-sub").textContent =
      `Low tank < ${currentThresholds.low_tank_threshold_pct.toFixed(0)}% · pH ${currentThresholds.soil_ph_min.toFixed(1)}–${currentThresholds.soil_ph_max.toFixed(1)}`;
  }

  function updateFieldsUI(data) {
    const fields = data.fields || {};
    const specs = data.telemetry_specs || {};

    Object.entries(fields).forEach(([deviceId, info]) => {
      const card = document.querySelector(`.field-card[data-device="${deviceId}"]`);
      if (!card) return;

      const latest = info.latest;
      const alerts = info.active_alerts || [];
      const badge = card.querySelector(".field-state-badge");

      card.classList.remove("field-unavailable", "field-stale", "field-alert");
      if (!info.available || !latest) {
        card.classList.add("field-unavailable");
        badge.textContent = "Unavailable";
        badge.className = "badge badge-muted field-state-badge";
      } else if (info.stale) {
        card.classList.add("field-stale");
        badge.textContent = "Stale";
        badge.className = "badge badge-warn field-state-badge";
      } else if (alerts.length > 0) {
        card.classList.add("field-alert");
        badge.textContent = `Alert (${alerts.length})`;
        badge.className = "badge badge-err field-state-badge";
      } else {
        badge.textContent = "Live";
        badge.className = "badge badge-ok field-state-badge";
      }

      const irrEl = card.querySelector(".field-irrigation-val");
      if (latest) {
        irrEl.textContent = latest.irrigation_active
          ? `ACTIVE (${fmtNum(latest.flow_l_min, 1, "L/min")})`
          : "IDLE (0.0 L/min)";
      } else {
        irrEl.textContent = "--";
      }

      const ageEl = card.querySelector(".field-age-val");
      ageEl.textContent = info.age_seconds !== null && info.age_seconds !== undefined
        ? `${info.age_seconds.toFixed(1)}s ago`
        : "No data";

      card.querySelectorAll(".metric-item").forEach((item) => {
        const key = item.getAttribute("data-metric");
        const valEl = item.querySelector(".metric-value");
        const raw = latest ? latest[key] : null;
        valEl.textContent = fmtMetricValue(key, raw, specs);
        item.classList.toggle("metric-alert", Boolean(latest && isMetricInAlert(key, raw)));
      });

      const runMeta = card.querySelector(".field-run-meta");
      runMeta.textContent = latest
        ? `Run: ${String(latest.run_id).slice(0, 12)} · Seq: #${latest.sequence} · Synthetic: ${latest.synthetic}`
        : "Run: -- · Seq: --";

      const alertsInline = card.querySelector(".field-alerts-inline");
      if (alerts.length > 0) {
        alertsInline.innerHTML = alerts
          .map((a) => `<span class="badge badge-err">${escapeHtml(a.event_type)}</span>`)
          .join(" ");
      } else {
        alertsInline.innerHTML = latest ? '<span class="badge badge-ok">Normal</span>' : "";
      }
    });
  }

  function updateAnalyticsUI(data) {
    const avg = data.avg_soil_moisture_pct;
    el("kpi-avg-moisture").textContent = avg !== null && avg !== undefined ? `${avg.toFixed(1)} %` : "-- %";

    const liters = data.total_estimated_water_liters ?? 0;
    el("kpi-water-liters").textContent = `${Number(liters).toFixed(2)} L`;

    const activeCount = data.active_irrigation_count ?? 0;
    const reportingCount = data.reporting_fields_count ?? 0;
    el("kpi-active-fields").textContent = `${activeCount} / 3`;
    el("kpi-active-sub").textContent = `Reporting fields: ${reportingCount} / 3`;

    const perField = data.per_field || {};
    const tbody = el("comparison-tbody");
    const rows = Object.values(perField).map((f) => {
      if (!f.available) {
        return `<tr>
          <td><strong>${escapeHtml(f.device_id)}</strong> (${escapeHtml(f.crop)})</td>
          <td colspan="7" class="muted">No data available yet</td>
          <td>${fmtNum(f.estimated_water_liters, 2, "L")}</td>
        </tr>`;
      }
      const irrBadge = f.irrigation_active
        ? `<span class="badge badge-info">ON</span>`
        : `<span class="badge badge-neutral">OFF</span>`;
      return `<tr>
        <td><strong>${escapeHtml(f.device_id)}</strong> (${escapeHtml(f.crop)})</td>
        <td>${fmtNum(f.soil_moisture_percent, 1, "%")}</td>
        <td>${fmtNum(f.soil_temperature_c, 1, "°C")} / ${fmtNum(f.air_temperature_c, 1, "°C")}</td>
        <td>${fmtNum(f.humidity_percent, 1, "%")}</td>
        <td>${fmtNum(f.soil_ph, 2, "")}</td>
        <td>${fmtNum(f.tank_level_percent, 1, "%")}</td>
        <td>${fmtNum(f.flow_l_min, 1, "L/min")}</td>
        <td>${irrBadge}</td>
        <td><strong>${fmtNum(f.estimated_water_liters, 2, "L")}</strong></td>
      </tr>`;
    });
    tbody.innerHTML = rows.length
      ? rows.join("")
      : '<tr><td colspan="9" class="empty-cell">Waiting for telemetry readings...</td></tr>';
  }

  function updateEventsUI(data) {
    const events = data.events || [];
    el("kpi-alert-count").textContent = events.length;

    const tbody = el("events-tbody");
    if (!events.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty-cell">No abnormal events detected yet.</td></tr>';
      return;
    }

    tbody.innerHTML = events
      .slice(0, 50)
      .map((ev) => {
        const sevClass = ev.severity === "critical" ? "badge-err" : "badge-warn";
        return `<tr>
          <td>${escapeHtml(ev.recorded_at)}</td>
          <td><strong>${escapeHtml(ev.device_id)}</strong></td>
          <td><code>${escapeHtml(ev.event_type)}</code></td>
          <td><span class="badge ${sevClass}">${escapeHtml(ev.severity)}</span></td>
          <td>${escapeHtml(ev.metric_name)}</td>
          <td>${Number(ev.metric_value).toFixed(2)} / ${Number(ev.threshold_value).toFixed(2)}</td>
          <td>${escapeHtml(ev.message)}</td>
        </tr>`;
      })
      .join("");
  }

  function refreshCharts() {
    const device = el("chart-device-select").value;
    const minutes = el("chart-minutes-select").value;
    const bust = Date.now();
    el("chart-moisture").src = `/api/charts/moisture?device=${encodeURIComponent(device)}&minutes=${encodeURIComponent(minutes)}&_t=${bust}`;
    el("chart-irrigation").src = `/api/charts/irrigation?device=${encodeURIComponent(device)}&minutes=${encodeURIComponent(minutes)}&_t=${bust}`;
  }

  async function pollAll() {
    const minutes = el("chart-minutes-select").value;
    const eventsDevice = el("events-device-select").value;
    try {
      const [statusResp, fieldsResp, analyticsResp, eventsResp] = await Promise.all([
        fetch("/api/status", { cache: "no-store" }),
        fetch("/api/fields", { cache: "no-store" }),
        fetch(`/api/analytics?minutes=${encodeURIComponent(minutes)}`, { cache: "no-store" }),
        fetch(`/api/events?device=${encodeURIComponent(eventsDevice)}&limit=50`, { cache: "no-store" }),
      ]);

      if (statusResp.ok) updateStatusUI(await statusResp.json());
      if (fieldsResp.ok) updateFieldsUI(await fieldsResp.json());
      if (analyticsResp.ok) updateAnalyticsUI(await analyticsResp.json());
      if (eventsResp.ok) updateEventsUI(await eventsResp.json());
    } catch (err) {
      console.warn("Dashboard polling error:", err);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    el("chart-device-select").addEventListener("change", refreshCharts);
    el("chart-minutes-select").addEventListener("change", () => {
      refreshCharts();
      pollAll();
    });
    el("events-device-select").addEventListener("change", pollAll);
    el("refresh-charts-btn").addEventListener("click", refreshCharts);

    pollAll();
    refreshCharts();
    setInterval(pollAll, POLL_MS);
    setInterval(refreshCharts, CHART_REFRESH_MS);
  });
})();
