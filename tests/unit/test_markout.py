"""Regression tests for maker-fill markouts (Phase 1.3) and the
toxicity-counter wiring (Phase 1.4).

The markout of a maker fill at simulation tick ``t`` with price ``p``
at horizon ``h`` is ``side_sign * (mid[t + h] - p)``: BUY fills gain
when the mid rises, SELL fills when it falls. Resolution happens at the
*top* of tick ``t + h`` (after that tick's mid move), before any new
fills at that tick are recorded — the hand-built price-path test below
pins that event order so an off-by-one cannot sneak in.
"""

from __future__ import annotations

from aegismm.backtest.markout import MarkoutTracker, side_sign
from aegismm.backtest.runner import BacktestConfig, run_backtest
from aegismm.core.types import Fill, Side


def _fill(fid: str, side: Side, price: int, tick: int) -> Fill:
    return Fill(
        fill_id=fid,
        client_order_id="a0",
        symbol="SIM-1",
        side=side,
        price_ticks=price,
        quantity=1,
        fee=0,
        timestamp=tick,
    )


class TestMarkoutTracker:
    def test_hand_built_price_path(self):
        """Off-by-one check: a fill at tick t marks to mid[t+h], never
        to its own tick's mid or to mid[t+h-1]."""
        tr = MarkoutTracker(duration=4)
        mids = [100, 105, 110, 115]  # mid value after each tick's move

        # Nothing has resolved at the first tick.
        assert tr.on_tick(0, mids[0]) == []
        tr.record_fill(_fill("m0", Side.BUY, 10, 0), 0)  # BUY 10 @ tick 0
        # h=1 falls due one tick later: 105 - 10 = +95 (favourable).
        assert tr.on_tick(1, mids[1]) == [(1, 95)]
        tr.record_fill(_fill("m1", Side.SELL, 20, 1), 1)  # SELL 20 @ tick 1
        # h=1: -(110 - 20) = -90 (adverse).
        assert tr.on_tick(2, mids[2]) == [(1, -90)]
        tr.record_fill(_fill("m2", Side.BUY, 5, 2), 2)  # BUY 5 @ tick 2
        # h=1: 115 - 5 = +110.
        assert tr.on_tick(3, mids[3]) == [(1, 110)]

        assert tr.values(1) == [95, -90, 110]
        assert tr.adverse_count(1) == 1

    def test_long_horizons_unresolved_at_run_end(self):
        """Fills too late in the run leave the long horizons unresolved
        (counted, not silently dropped or zero-filled)."""
        tr = MarkoutTracker(duration=4)
        for fid, tick in (("m0", 0), ("m1", 1), ("m2", 2)):
            tr.record_fill(_fill(fid, Side.BUY, 10, tick), tick)
        for t in range(4):
            tr.on_tick(t, 100 + 5 * t)
        assert tr.unresolved(5) == 3
        assert tr.unresolved(20) == 3
        assert tr.values(5) == []
        assert tr.values(20) == []

    def test_side_signs(self):
        assert side_sign(Side.BUY) == 1
        assert side_sign(Side.SELL) == -1


class TestRunnerMarkoutWiring:
    def test_default_run_has_no_toxicity_counts(self):
        """use_markout defaults to False: even a toxic run records none."""
        m = run_backtest(
            BacktestConfig(
                scenario_name="toxic_informed_flow", seed=42, strategy_type="adaptive"
            )
        )
        assert m.toxicity_count == 0

    def test_markout_updates_toxicity_counter(self):
        """With the flag on, adverse h=5 markouts bump the strategy's
        toxicity counter, visible in the metrics."""
        m = run_backtest(
            BacktestConfig(
                scenario_name="toxic_informed_flow",
                seed=42,
                strategy_type="adaptive",
                use_markout=True,
            )
        )
        assert m.toxicity_count > 0

    def test_fixed_strategy_ignores_markout(self):
        """The fixed strategy has no toxicity state: the flag is inert
        and the run is identical with it on or off."""
        off = run_backtest(
            BacktestConfig(
                scenario_name="toxic_informed_flow", seed=42, strategy_type="fixed"
            )
        )
        on = run_backtest(
            BacktestConfig(
                scenario_name="toxic_informed_flow",
                seed=42,
                strategy_type="fixed",
                use_markout=True,
            )
        )
        assert on.summary() == off.summary()
