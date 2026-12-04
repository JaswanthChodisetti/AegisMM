"""Golden files for the eight T1 scenarios.

Each golden file (``tests/golden/golden/<name>.json``) holds the
:class:`~aegismm.exchange.simulator.simulator.SimulationResult.summary()`
dict for seed 42. Regenerate with::

    python -m tests.golden.generate  # writes/overwrites the goldens

The goldens pin the deterministic output — state hash, final mid,
realized vol, spreads, fill counts — so any engine, fee or RNG
change that shifts the stream is caught here first.
"""

import json
from pathlib import Path

import pytest

from aegismm.exchange.simulator.scenarios import get_scenario, list_scenarios
from aegismm.exchange.simulator.simulator import run_scenario

GOLDEN_DIR = Path(__file__).parent / "golden"
SEED = 42


def _golden_path(name: str) -> Path:
    return GOLDEN_DIR / f"{name}.json"


def test_golden_files_cover_all_eight_scenarios():
    assert set(list_scenarios()) == {p.stem for p in GOLDEN_DIR.glob("*.json")}


@pytest.mark.parametrize("name", list_scenarios())
def test_scenario_summary_matches_golden(name):
    golden = json.loads(_golden_path(name).read_text())
    result = run_scenario(SEED, get_scenario(name))
    assert result.summary() == golden, f"{name}: simulator output drifted from the golden file"


def test_golden_state_hash_is_a_sha256_hexdigest():
    for name in list_scenarios():
        golden = json.loads(_golden_path(name).read_text())
        assert len(golden["state_hash"]) == 64
        int(golden["state_hash"], 16)  # raises if not hex
