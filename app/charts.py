"""Thread-safe Matplotlib historical data visualizations for Group 3."""

from __future__ import annotations

import io
from typing import Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from app.config import AppConfig, DEVICE_IDS
from app.models import TelemetryReading

DEVICE_COLORS: dict[str, str] = {
    "field01": "#1b7a46",
    "field02": "#2563eb",
    "field03": "#d97706",
}


class ChartGenerator:
    """Generates headless PNG charts using Matplotlib's thread-safe Figure API."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.from_env()

    @staticmethod
    def _select_devices(
        readings_by_device: dict[str, list[TelemetryReading]],
        device_filter: str,
    ) -> list[tuple[str, list[TelemetryReading]]]:
        if device_filter and device_filter != "all":
            keys: Iterable[str] = [device_filter]
        else:
            ordered = [d for d in DEVICE_IDS if d in readings_by_device]
            extras = [d for d in readings_by_device if d not in ordered]
            keys = ordered + extras
        return [(dev, readings_by_device.get(dev, [])) for dev in keys]

    @staticmethod
    def _render_png(fig: Figure) -> bytes:
        buf = io.BytesIO()
        FigureCanvasAgg(fig).print_png(buf)
        return buf.getvalue()

    @staticmethod
    def _render_empty(title: str, subtitle: str) -> bytes:
        fig = Figure(figsize=(9, 4.8), dpi=110)
        fig.patch.set_facecolor("#ffffff")
        ax = fig.add_subplot(1, 1, 1)
        ax.set_facecolor("#f8fafc")
        ax.text(
            0.5,
            0.55,
            "No historical telemetry data available yet",
            ha="center",
            va="center",
            fontsize=12,
            fontweight="bold",
            color="#334155",
            transform=ax.transAxes,
        )
        ax.text(
            0.5,
            0.40,
            subtitle,
            ha="center",
            va="center",
            fontsize=9.5,
            color="#64748b",
            transform=ax.transAxes,
        )
        ax.set_title(title, fontsize=12, fontweight="bold", color="#0f172a", pad=12)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_edgecolor("#e2e8f0")
        fig.tight_layout()
        return ChartGenerator._render_png(fig)

    def generate_moisture_chart(
        self,
        readings_by_device: dict[str, list[TelemetryReading]],
        device_filter: str = "all",
        minutes: int = 60,
    ) -> bytes:
        """Render PNG chart #1: Soil moisture (%) and soil temperature (°C) over time
        with a reference threshold line for DRY_SOIL_THRESHOLD_PCT.
        """
        series = self._select_devices(readings_by_device, device_filter)
        scope_label = "All Fields" if device_filter == "all" else device_filter
        title = f"Soil Moisture & Temperature — {scope_label} (Last {minutes} min)"

        if not any(points for _, points in series):
            return self._render_empty(
                title,
                f"Dry-soil threshold: {self.config.dry_soil_threshold_pct:.1f}% | Waiting for group03/# MQTT messages",
            )

        fig = Figure(figsize=(9, 5.2), dpi=110)
        fig.patch.set_facecolor("#ffffff")
        ax_moist, ax_temp = fig.subplots(2, 1, sharex=True)

        for device_id, points in series:
            if not points:
                continue
            ordered = sorted(points, key=lambda r: (r.timestamp, r.sequence))
            times = [r.timestamp for r in ordered]
            moist = [r.soil_moisture_percent for r in ordered]
            temps = [r.soil_temperature_c for r in ordered]
            color = DEVICE_COLORS.get(device_id, "#475569")

            ax_moist.plot(
                times,
                moist,
                marker="o",
                markersize=3.5,
                linewidth=1.8,
                color=color,
                label=device_id,
            )
            ax_temp.plot(
                times,
                temps,
                marker="s",
                markersize=3.0,
                linewidth=1.6,
                linestyle="-",
                color=color,
                label=device_id,
            )

        ax_moist.axhline(
            self.config.dry_soil_threshold_pct,
            color="#dc2626",
            linestyle="--",
            linewidth=1.3,
            label=f"Dry soil threshold ({self.config.dry_soil_threshold_pct:.0f}%)",
        )
        ax_moist.set_ylabel("Soil Moisture (%)", fontsize=9.5)
        ax_moist.set_ylim(0, 105)
        ax_moist.grid(True, alpha=0.25)
        ax_moist.legend(loc="upper right", fontsize=8, framealpha=0.9)
        ax_moist.set_title(title, fontsize=11.5, fontweight="bold", color="#0f172a", pad=10)

        ax_temp.set_ylabel("Soil Temp (°C)", fontsize=9.5)
        ax_temp.set_xlabel("Time (UTC)", fontsize=9.5)
        ax_temp.grid(True, alpha=0.25)
        ax_temp.legend(loc="upper right", fontsize=8, framealpha=0.9)
        ax_temp.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
        fig.autofmt_xdate(rotation=25)
        fig.tight_layout()
        return self._render_png(fig)

    def generate_irrigation_chart(
        self,
        readings_by_device: dict[str, list[TelemetryReading]],
        device_filter: str = "all",
        minutes: int = 60,
    ) -> bytes:
        """Render PNG chart #2: Water tank level (%) / flow rate (L/min) and Soil pH
        over time with reference threshold lines for LOW_TANK_THRESHOLD_PCT and SOIL_PH_MIN/MAX.
        """
        series = self._select_devices(readings_by_device, device_filter)
        scope_label = "All Fields" if device_filter == "all" else device_filter
        title = f"Water Tank, Flow Rate & Soil pH — {scope_label} (Last {minutes} min)"

        if not any(points for _, points in series):
            return self._render_empty(
                title,
                (
                    f"Low-tank threshold: {self.config.low_tank_threshold_pct:.1f}% | "
                    f"Normal pH: {self.config.soil_ph_min:.1f}–{self.config.soil_ph_max:.1f}"
                ),
            )

        fig = Figure(figsize=(9, 5.2), dpi=110)
        fig.patch.set_facecolor("#ffffff")
        ax_tank, ax_ph = fig.subplots(2, 1, sharex=True)
        ax_flow = ax_tank.twinx()

        for device_id, points in series:
            if not points:
                continue
            ordered = sorted(points, key=lambda r: (r.timestamp, r.sequence))
            times = [r.timestamp for r in ordered]
            tanks = [r.tank_level_percent for r in ordered]
            flows = [r.flow_l_min for r in ordered]
            phs = [r.soil_ph for r in ordered]
            color = DEVICE_COLORS.get(device_id, "#475569")

            ax_tank.plot(
                times,
                tanks,
                marker="o",
                markersize=3.5,
                linewidth=1.8,
                color=color,
                label=f"{device_id} tank %",
            )
            ax_flow.plot(
                times,
                flows,
                linestyle=":",
                linewidth=1.4,
                color=color,
                alpha=0.75,
                label=f"{device_id} flow",
            )
            ax_ph.plot(
                times,
                phs,
                marker="d",
                markersize=3.2,
                linewidth=1.6,
                color=color,
                label=device_id,
            )

        ax_tank.axhline(
            self.config.low_tank_threshold_pct,
            color="#dc2626",
            linestyle="--",
            linewidth=1.3,
            label=f"Low tank ({self.config.low_tank_threshold_pct:.0f}%)",
        )
        ax_tank.set_ylabel("Water Tank (%)", fontsize=9.5)
        ax_tank.set_ylim(0, 105)
        ax_tank.grid(True, alpha=0.25)
        ax_tank.set_title(title, fontsize=11.5, fontweight="bold", color="#0f172a", pad=10)
        ax_flow.set_ylabel("Flow (L/min)", fontsize=9, color="#475569")

        lines_l, labels_l = ax_tank.get_legend_handles_labels()
        lines_r, labels_r = ax_flow.get_legend_handles_labels()
        ax_tank.legend(
            lines_l + lines_r,
            labels_l + labels_r,
            loc="upper right",
            fontsize=7.5,
            ncol=2,
            framealpha=0.9,
        )

        ax_ph.axhspan(
            self.config.soil_ph_min,
            self.config.soil_ph_max,
            color="#dcfce7",
            alpha=0.45,
            label=f"Normal pH ({self.config.soil_ph_min:.1f}–{self.config.soil_ph_max:.1f})",
        )
        ax_ph.axhline(self.config.soil_ph_min, color="#d97706", linestyle="--", linewidth=1.1)
        ax_ph.axhline(self.config.soil_ph_max, color="#d97706", linestyle="--", linewidth=1.1)
        ax_ph.set_ylabel("Soil pH", fontsize=9.5)
        ax_ph.set_xlabel("Time (UTC)", fontsize=9.5)
        ax_ph.set_ylim(0, 14)
        ax_ph.grid(True, alpha=0.25)
        ax_ph.legend(loc="upper right", fontsize=8, framealpha=0.9)
        ax_ph.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))

        fig.autofmt_xdate(rotation=25)
        fig.tight_layout()
        return self._render_png(fig)
