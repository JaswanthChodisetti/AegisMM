"""Typed scenario configurations for the T1 market-flow simulator.

Each scenario is a frozen, fully-typed config object with documented
parameters. All stochastic rates are integers in **basis points**
(0..10000) so no float crosses a module boundary; the simulator's
internal RNG consumes them via integer comparisons.

Registry contract:

* ``get_scenario(name)`` — the typed config, or :class:`UnknownScenario`.
* ``list_scenarios()`` — the eight scenario names, in stable order.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "ScenarioConfig",
    "UnknownScenario",
    "get_scenario",
    "list_scenarios",
    "SCENARIO_NAMES",
]


class UnknownScenario(LookupError):
    """Raised by :func:`get_scenario` for an unknown scenario name."""


@dataclass(frozen=True)
class ScenarioConfig:
    """One named market-flow scenario.

    Parameters
    ----------
    name, description
        Identity and one-line semantics.
    duration
        Number of simulated ticks (engine steps).
    starting_mid
        Integer-tick mid at tick 0; the book is seeded around it.
    spread_ticks
        Quoted half-spread used to seed and refresh the book.
    depth_levels, level_size
        Resting levels per side and base quantity per level at seeding.
    drift
        Deterministic mid change per tick (signed ticks).
    volatility
        Uniform random mid shock, ± ticks, per tick.
    regime_shift_at
        Tick index (0..duration) at which the regime jumps, or None.
    regime_shift_drift, regime_shift_jump
        New drift and one-off mid jump applied at the shift tick.
    liquidity_withdrawal_bps
        Fraction (in bps) of resting orders cancelled at the shift tick
        (a crash-style withdrawal); 0 means none.
    quote_rate_bps, arrival_rate_bps, cancel_rate_bps
        Per-tick probabilities: refresh a noise quote around the mid,
        arrive a market order, cancel one of the simulator's own resting
        orders.
    size_min, size_max
        Base-quantity range for market orders.
    informed_fraction_bps, signal_quality_bps
        Fraction of arriving market orders that are *informed* (their
        side is chosen against the simulator's knowledge of the next
        mid move) and the probability that such an order is on the
        correct side. Both 0 for all non-toxic scenarios.
    """

    name: str
    description: str
    duration: int = 400
    starting_mid: int = 20_000
    spread_ticks: int = 20
    depth_levels: int = 5
    level_size: int = 10
    drift: int = 0
    volatility: int = 20
    regime_shift_at: int | None = None
    regime_shift_drift: int = 0
    regime_shift_jump: int = 0
    liquidity_withdrawal_bps: int = 0
    quote_rate_bps: int = 3_000
    arrival_rate_bps: int = 2_000
    cancel_rate_bps: int = 1_000
    size_min: int = 1
    size_max: int = 5
    informed_fraction_bps: int = 0
    signal_quality_bps: int = 0


def _scenarios() -> tuple[ScenarioConfig, ...]:
    """The eight T1 scenarios as typed config objects."""
    return (
        ScenarioConfig(
            "normal",
            "stationary noise around the mid: zero drift, low volatility",
        ),
        ScenarioConfig(
            "bull",
            "persistent upward drift, low volatility",
            drift=10,
        ),
        ScenarioConfig(
            "bear",
            "persistent downward drift, low volatility",
            drift=-10,
        ),
        ScenarioConfig(
            "high_volatility",
            "zero drift but large symmetric mid shocks",
            volatility=400,
        ),
        ScenarioConfig(
            "crash",
            "sharp downward regime shift with liquidity withdrawal",
            duration=400,
            regime_shift_at=160,
            regime_shift_drift=-200,
            regime_shift_jump=-800,
            liquidity_withdrawal_bps=5_000,
        ),
        ScenarioConfig(
            "rally",
            "sharp upward regime shift",
            duration=400,
            regime_shift_at=160,
            regime_shift_drift=200,
            regime_shift_jump=800,
        ),
        ScenarioConfig(
            "thin_liquidity",
            "low depth, wide spread, small order sizes",
            spread_ticks=40,
            depth_levels=2,
            level_size=1,
            size_min=1,
            size_max=2,
            arrival_rate_bps=1_000,
        ),
        ScenarioConfig(
            "toxic_informed_flow",
            "market flow strongly correlated with the next mid move",
            volatility=60,
            informed_fraction_bps=8_000,
            signal_quality_bps=9_000,
        ),
    )


_REGISTRY: dict[str, ScenarioConfig] = {s.name: s for s in _scenarios()}
SCENARIO_NAMES: tuple[str, ...] = tuple(_REGISTRY)


def get_scenario(name: str) -> ScenarioConfig:
    """Return the scenario config for ``name``.

    Raises :class:`UnknownScenario` (a ``LookupError``) with the unknown
    name and the list of valid names — never a silent fallback.
    """
    try:
        return _REGISTRY[name]
    except KeyError:
        valid = ", ".join(_REGISTRY)
        raise UnknownScenario(
            f"unknown scenario {name!r}; valid names: {valid}"
        ) from None


def list_scenarios() -> tuple[str, ...]:
    """The eight scenario names in stable definition order."""
    return SCENARIO_NAMES
