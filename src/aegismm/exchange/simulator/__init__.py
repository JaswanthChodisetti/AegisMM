"""T1 Exchange Simulator.

Provides the deterministic market-flow simulator and typed scenario
configurations for the AegisMM Yubi Engineering Challenge.

Public exports (from the simulator module):

* :class:`SimulationResult` — immutable result of a scenario run.
* :func:`run_scenario` — run a scenario with a seed, return results.

Scenario configurations (from scenarios module):

* :class:`ScenarioConfig` — typed scenario parameters.
* :func:`get_scenario` — get a scenario by name.
* :func:`list_scenarios` — enumerate the eight scenario names.
* :class:`UnknownScenario` — raised for unknown scenario names.
"""

from __future__ import annotations

from aegismm.exchange.simulator.scenarios import (
    ScenarioConfig,
    UnknownScenario,
    get_scenario,
    list_scenarios,
)
from aegismm.exchange.simulator.simulator import SimulationResult, run_scenario

__all__ = [
    "SimulationResult",
    "run_scenario",
    "ScenarioConfig",
    "UnknownScenario",
    "get_scenario",
    "list_scenarios",
]