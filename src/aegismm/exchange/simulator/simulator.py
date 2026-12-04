"""Seeded market-flow simulator driving the T1 exchange engine.

Design rules (binding — see docs/T1_NOTES.md):

* **Own RNG, no global state, no wall clock.** The simulator owns a
  single ``random.Random(seed)`` instance and draws from it in a fixed
  call order (documented below); it never touches the global RNG, never
  reads time, and is byte-deterministic for a fixed ``(seed, scenario)``
  pair — including across ``PYTHONHASHSEED``.
* **Public API only.** The simulator drives the engine exclusively
  through the ``Exchange`` protocol surface (``submit_order``,
  ``cancel``, ``book_snapshot``, ``market_state``) plus
  ``state_hash()`` for verification. It never reaches into engine
  internals, and nothing in the exchange layer imports the simulator.
* **Flow agents are order generators, not strategies.** The two
  internal participants — a mid-maker (rests noise limit quotes around
  the simulated mid) and a market flow (arrives market orders,
  optionally informed) — are plain objects inside this module. They do
  NOT implement the ``Strategy`` protocol and must not be confused with
  tournament strategies.

RNG call order (fixed; changing it changes the stream):

0. **Path pre-generation.** All ``duration`` volatility draws
   (``randint``) happen up front, so the simulated mid path is fully
   known before trading. This is what makes *informed* flow genuinely
   informed: at tick ``t`` the flow knows the real move of tick
   ``t+1`` and, with probability ``signal_quality_bps`` (in bps),
   trades on the side of that move.
1. Per tick: ``random()`` for the quote-refresh decision;
2. ``random()`` for the market-arrival decision;
3. on arrival: ``randint`` for the size, then ``random()`` for the
   informed-fraction decision, then — if informed — ``random()`` for
   the signal-quality decision, otherwise ``random()`` for the side
   coin-flip;
4. ``random()`` for the cancel decision (only when a resting quote
   exists);
5. on cancel: ``randrange`` to pick which resting order to cancel.

All scenario rates are basis points (integers 0..10000); a draw fires
when ``rng.random() * 10000 < rate_bps`` (exact, deterministic).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from aegismm.core.types import Order, OrderType, Side, TimeInForce
from aegismm.exchange.engine import ExchangeEngine
from aegismm.exchange.fees import FeeConfig
from aegismm.exchange.simulator.scenarios import ScenarioConfig

__all__ = ["SimulationResult", "run_scenario"]

_BPS = 10_000
_MM_ID = "mid"
_FLOW_ID = "flow"
_STARTING_CASH = 10_000_000


@dataclass(frozen=True)
class SimulationResult:
    """Deterministic output of one scenario run.

    All numeric fields are integers (ticks / counts / basis points) so
    nothing non-integer crosses the module boundary.
    """

    scenario: str
    seed: int
    symbol: str
    engine: ExchangeEngine
    state_hash: str
    final_mid: int
    realized_vol: int
    average_spread: int
    trade_count: int
    fill_count: int
    informed_fill_count: int
    informed_adverse_count: int

    def summary(self) -> dict:
        """Plain-dict summary for golden files (engine excluded)."""
        return {
            "scenario": self.scenario,
            "seed": self.seed,
            "state_hash": self.state_hash,
            "final_mid": self.final_mid,
            "realized_vol": self.realized_vol,
            "average_spread": self.average_spread,
            "trade_count": self.trade_count,
            "fill_count": self.fill_count,
            "informed_fill_count": self.informed_fill_count,
            "informed_adverse_count": self.informed_adverse_count,
        }


def _rate_fires(rng: random.Random, rate_bps: int) -> bool:
    return rng.random() * _BPS < rate_bps


def _seed_book(engine: ExchangeEngine, scenario: ScenarioConfig, symbol: str) -> list[str]:
    """Post the deterministic initial depth (no RNG draws).

    ``depth_levels`` levels per side around ``starting_mid``: bids at
    ``mid - half_spread - i``, asks at ``mid + half_spread + i``, each
    of size ``level_size``. Returns the resting order ids, oldest first.
    """
    resting: list[str] = []
    half = scenario.spread_ticks // 2
    for i in range(scenario.depth_levels):
        for side, px in (
            (Side.BUY, max(0, scenario.starting_mid - half - i)),
            (Side.SELL, scenario.starting_mid + half + i),
        ):
            oid = str(len(resting))
            order = Order(
                oid,
                _MM_ID,
                symbol,
                side,
                OrderType.LIMIT,
                px,
                scenario.level_size,
                0,
            )
            engine.submit_order(order)
            resting.append(oid)
    return resting


def run_scenario(
    seed: int,
    scenario: ScenarioConfig,
    *,
    symbol: str = "SIM-1",
    fees: FeeConfig | None = None,
) -> SimulationResult:
    """Run one scenario to completion and return the deterministic result.

    The same ``(seed, scenario, symbol, fees)`` inputs always produce the
    same :attr:`SimulationResult.state_hash`, in-process and across
    processes / ``PYTHONHASHSEED`` values.
    """
    rng = random.Random(seed)
    engine = ExchangeEngine(symbol=symbol, fees=fees)
    engine.register_participant(_MM_ID, _STARTING_CASH)
    engine.register_participant(_FLOW_ID, _STARTING_CASH)

    # (0) pre-generate the full volatility path
    vol_draws = [
        rng.randint(-scenario.volatility, scenario.volatility) for _ in range(scenario.duration)
    ]

    def move_at(i: int) -> int:
        m = vol_draws[i]
        if scenario.regime_shift_at is not None:
            if i == scenario.regime_shift_at:
                m += scenario.regime_shift_jump
            if i > scenario.regime_shift_at:
                m += scenario.regime_shift_drift
        else:
            m += scenario.drift
        return m

    mm_resting = _seed_book(engine, scenario, symbol)
    order_seq = len(mm_resting)
    mids: list[int] = []
    spreads: list[int] = []
    informed_fills = 0
    informed_adverse = 0
    fills_snapshot = len(engine.fills)

    mid = scenario.starting_mid
    for tick in range(scenario.duration):
        move = move_at(tick)
        mid += move
        mids.append(mid)

        # liquidity withdrawal at the regime shift: cancel oldest resting orders
        if (
            scenario.regime_shift_at == tick
            and scenario.liquidity_withdrawal_bps > 0
            and mm_resting
        ):
            drop = (len(mm_resting) * scenario.liquidity_withdrawal_bps) // _BPS
            for oid in mm_resting[:drop]:
                engine.cancel(oid)
            mm_resting = mm_resting[drop:]

        # (1) quote refresh: cancel the oldest resting quote, re-quote both sides
        if _rate_fires(rng, scenario.quote_rate_bps):
            if mm_resting:
                engine.cancel(mm_resting.pop(0))
            for side, px in (
                (Side.BUY, max(0, mid - scenario.spread_ticks)),
                (Side.SELL, max(0, mid + scenario.spread_ticks)),
            ):
                oid = str(order_seq)
                order_seq += 1
                order = Order(
                    oid,
                    _MM_ID,
                    symbol,
                    side,
                    OrderType.LIMIT,
                    px,
                    scenario.level_size,
                    tick,
                )
                engine.submit_order(order)
                mm_resting.append(oid)

        # (2) market arrival (optionally informed)
        if _rate_fires(rng, scenario.arrival_rate_bps):
            oid = str(order_seq)
            order_seq += 1
            size = rng.randint(scenario.size_min, scenario.size_max)
            next_move = move_at(tick + 1) if tick + 1 < scenario.duration else 0
            is_informed = _rate_fires(rng, scenario.informed_fraction_bps)
            if is_informed:
                # informed: the flow knows the real move of tick+1 (the
                # path is pre-generated) and, with probability
                # signal_quality_bps, trades on the side of that move
                # (a zero move ties to BUY when the signal fires).
                with_signal = _rate_fires(rng, scenario.signal_quality_bps)
                if next_move >= 0:
                    side = Side.BUY if with_signal else Side.SELL
                else:
                    side = Side.SELL if with_signal else Side.BUY
            else:
                side = Side.BUY if rng.random() < 0.5 else Side.SELL

            order = Order(
                oid,
                _FLOW_ID,
                symbol,
                side,
                OrderType.MARKET,
                None,
                size,
                tick,
                time_in_force=TimeInForce.IOC,
            )
            fills_before = fills_snapshot
            engine.submit_order(order)
            fills_snapshot = len(engine.fills)

            # adverse-selection measure: an *informed* order is adverse
            # to the mid-maker when the following mid move went in the
            # order's side (bought into a falling market, sold into a
            # rising one). Counted once per filled informed order.
            if is_informed:
                for fill in engine.fills[fills_before:]:
                    if fill.client_order_id == oid:
                        informed_fills += 1
                        if (side is Side.BUY and next_move > 0) or (
                            side is Side.SELL and next_move < 0
                        ):
                            informed_adverse += 1
                        break

        # (3) random cancel of one of the mid-maker's resting orders
        if mm_resting and _rate_fires(rng, scenario.cancel_rate_bps):
            idx = rng.randrange(len(mm_resting))
            oid = mm_resting.pop(idx)
            engine.cancel(oid)

        # book stats for this tick
        spreads.append(engine.market_state(symbol).spread_ticks)

    avg_spread = sum(spreads) // len(spreads) if spreads else 0
    realized_vol = 0
    if len(mids) > 1:
        realized_vol = sum(abs(mids[i] - mids[i - 1]) for i in range(1, len(mids))) // (
            len(mids) - 1
        )

    return SimulationResult(
        scenario=scenario.name,
        seed=seed,
        symbol=symbol,
        engine=engine,
        state_hash=engine.state_hash(),
        final_mid=mids[-1],
        realized_vol=realized_vol,
        average_spread=avg_spread,
        trade_count=len(engine.trades),
        fill_count=len(engine.fills),
        informed_fill_count=informed_fills,
        informed_adverse_count=informed_adverse,
    )
