"""Telemetry stream scenario generators and live batch synthesizers."""

from backend.pipeline.scenarios import (
    SCENARIO_SPECS,
    generate_batch_events,
    generate_scenario_stream,
    get_scenario_info,
    list_scenarios,
)

__all__ = [
    "SCENARIO_SPECS",
    "generate_batch_events",
    "generate_scenario_stream",
    "get_scenario_info",
    "list_scenarios",
]
