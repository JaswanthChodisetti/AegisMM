"""Regression tests for the sticky max-loss kill switch (BacktestConfig.max_loss_limit_ticks).

The kill switch is an adaptive-strategy safety layer: once engine PnL
(unrealized + realized, pre-fee, at the current mid) drops to or below
``-max_loss_limit_ticks``, the runner cancels every resting MM order and
blocks all further strategy quoting for the rest of the run. It is
sticky (latched) — there is no in-run reset. Disabled when the limit is
0 (default) or when the strategy type is not adaptive.
"""

from __future__ import annotations

from aegismm.backtest.runner import BacktestConfig, run_backtest


def test_kill_switch_latches_on_forced_losing_run():
    """Bear drift guarantees eventual losses; a 1-tick limit latches early."""
    m = run_backtest(
        BacktestConfig(
            scenario_name="bear",
            seed=42,
            strategy_type="adaptive",
            max_loss_limit_ticks=1,
        )
    )
    assert m.kill_switch_latched is True
    assert 0 <= m.kill_switch_at_tick < 400


def test_kill_switch_stops_trading_after_latch():
    """After the latch no MM orders rest: total fills stop growing,
    strictly fewer than the same run allowed to trade to completion."""
    latched = run_backtest(
        BacktestConfig(
            scenario_name="bear",
            seed=42,
            strategy_type="adaptive",
            max_loss_limit_ticks=1,
        )
    )
    default = run_backtest(
        BacktestConfig(scenario_name="bear", seed=42, strategy_type="adaptive")
    )
    assert latched.fills < default.fills


def test_kill_switch_disabled_by_default():
    """Limit 0 (default) keeps prior behaviour: no latch, full run."""
    m = run_backtest(
        BacktestConfig(scenario_name="bear", seed=42, strategy_type="adaptive")
    )
    assert m.kill_switch_latched is False
    assert m.kill_switch_at_tick == -1


def test_kill_switch_ignored_for_fixed_strategy():
    """The kill switch is adaptive-only: a fixed run with a limit set is
    byte-identical to the same run without one."""
    limited = run_backtest(
        BacktestConfig(
            scenario_name="bear",
            seed=42,
            strategy_type="fixed",
            max_loss_limit_ticks=1,
        )
    )
    default = run_backtest(
        BacktestConfig(scenario_name="bear", seed=42, strategy_type="fixed")
    )
    assert limited.summary() == default.summary()
    assert limited.kill_switch_latched is False
    assert limited.kill_switch_at_tick == -1
