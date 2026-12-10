"""Bounded, deterministic simulation scenarios for demo surfaces.

These fixtures are explicitly synthetic. They must never be stored as SensorReading
rows, mixed into production datasets, or presented as live measurements.
"""
from __future__ import annotations

from typing import Any

SIMULATION_SCENARIO_VERSION = "1"

# Seeded plant-room pump/chiller example used by detector discovery and no-source demos.
SCENARIOS: dict[str, dict[str, Any]] = {
    "plant_room_pump": {
        "id": "plant_room_pump",
        "title": "Irrigation / plant-room pump (example)",
        "asset_type": "pump",
        "unit": "mm/s",
        "sample_interval_s": 60,
        "states": {
            "normal": {
                "label": "Normal pattern (example)",
                "points": [
                    {"t_offset_s": 0, "value": 1.8, "quality": "example"},
                    {"t_offset_s": 60, "value": 1.9, "quality": "example"},
                    {"t_offset_s": 120, "value": 1.85, "quality": "example"},
                ],
            },
            "unusual": {
                "label": "Unusual pattern (example, not a diagnosis)",
                "points": [
                    {"t_offset_s": 0, "value": 2.6, "quality": "example"},
                    {"t_offset_s": 60, "value": 2.9, "quality": "example"},
                    {"t_offset_s": 120, "value": 3.1, "quality": "example"},
                ],
            },
            "missing": {
                "label": "Missing data (example)",
                "points": [
                    {"t_offset_s": 0, "value": None, "quality": "missing"},
                    {"t_offset_s": 60, "value": None, "quality": "missing"},
                    {"t_offset_s": 120, "value": None, "quality": "missing"},
                ],
            },
        },
    },
}


def list_scenarios() -> list[dict[str, Any]]:
    out = []
    for s in SCENARIOS.values():
        out.append(
            {
                "id": s["id"],
                "title": s["title"],
                "asset_type": s["asset_type"],
                "unit": s["unit"],
                "scenario_version": SIMULATION_SCENARIO_VERSION,
                "provenance": "simulated",
                "states": sorted(s["states"].keys()),
            }
        )
    return out


def build_simulation_payload(
    scenario_id: str,
    *,
    state: str = "normal",
    seed: str = "demo",
) -> dict[str, Any] | None:
    scenario = SCENARIOS.get(scenario_id)
    if scenario is None:
        return None
    st = scenario["states"].get(state)
    if st is None:
        return None
    return {
        "mode": "simulation",
        "scenario_id": scenario["id"],
        "scenario_version": SIMULATION_SCENARIO_VERSION,
        "seed": seed,
        "provenance": "simulated",
        "title": scenario["title"],
        "asset_type": scenario["asset_type"],
        "unit": scenario["unit"],
        "sample_interval_s": scenario["sample_interval_s"],
        "state": state,
        "state_label": st["label"],
        "points": list(st["points"]),
        "disclaimer": (
            "Example values only. No data source is connected. "
            "Not a measurement, prediction, or operational outcome."
        ),
    }
