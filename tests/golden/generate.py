"""Regenerate the T1 scenario golden files.

Usage::

    PYTHONPATH=src python -m tests.golden.generate
"""

from __future__ import annotations

import json
from pathlib import Path

from aegismm.exchange.simulator.scenarios import get_scenario, list_scenarios
from aegismm.exchange.simulator.simulator import run_scenario

GOLDEN_DIR = Path(__file__).parent / "golden"
SEED = 42


def main() -> None:
    GOLDEN_DIR.mkdir(exist_ok=True)
    for name in list_scenarios():
        result = run_scenario(SEED, get_scenario(name))
        path = GOLDEN_DIR / f"{name}.json"
        path.write_text(json.dumps(result.summary(), sort_keys=True, indent=2) + "\n")
        print(f"{name}: {result.state_hash[:16]}…")


if __name__ == "__main__":
    main()
