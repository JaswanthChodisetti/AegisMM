"""Regression tests for the sticky max-loss kill switch (BacktestConfig.max_loss_limit_ticks).

The kill switch stops trading when engine PnL (unrealized + realized, pre-fee,
at the current mid) drops to or below -max_loss_limit_ticks. It is
sticky (latched) — there is no in-run reset.

Disabled when limit = 0. Applies to both Fixed and Adaptive strategies.
"""

from __future__ import annotations

from aegismm.backtest.runner import BacktestConfig, run_backtest


def test_kill_switch_enabled_by_default():
    """Limit 500000 (default) does not latch on normal bear scenario."""
    m = run_backtest(
        BacktestConfig(scenario_name="bear", seed=42, strategy_type="fixed")
    )
    assert m.kill_switch_latched is False
    assert m.kill_switch_at_tick == -1


def test_kill_switch_latches_on_forced_losing_run():
    """Crash scenario guarantees losses; limit 1-tick latches early."""
    m = run_backtest(
        BacktestConfig(
            scenario_name="crash",
            seed=42,
            max_loss_limit_ticks=1,
        )
    )
    assert m.kill_switch_latched is True
    assert 0 <= m.kill_switch_at_tick < 400


def test_kill_switch_stops_trading_after_latch():
    """After the latch no MM orders rest: total fills stop growing,
    strictly fewer than the same run with switch disabled."""
    latched = run_backtest(
        BacktestConfig(
            scenario_name="crash",
            seed=42,
            max_loss_limit_ticks=1,
        )
    )
    no_limit = run_backtest(
        BacktestConfig(
            scenario_name="crash",
            seed=42,
            max_loss_limit_ticks=0
        )
    )
    assert latched.fills < no_limit.fills


def test_kill_switch_disabled_when_zero():
    """Limit 0 disables the kill switch: full run, no latch."""
    m = run_backtest(
        BacktestConfig(
            scenario_name="crash",
            seed=42,
            max_loss_limit_ticks=0
        )
    )
    assert m.kill_switch_latched is False
    assert m.kill_switch_at_tick == -1


def test_kill_switch_applies_to_fixed_strategy():
    """The kill switch applies to Fixed strategy too: with limit set,
    trading stops when PnL drops below -limit."""
    latched = run_backtest(
        BacktestConfig(
            scenario_name="crash",
            seed=42,
            strategy_type="fixed",
            max_loss_limit_ticks=1,
        )
    )
    no_limit = run_backtest(
        BacktestConfig(
            scenario_name="crash",
            seed=42,
            strategy_type="fixed",
            max_loss_limit_ticks=0
        )
    )
    assert latched.kill_switch_latched is True
    assert latched.fills < no_limit.fills


def test_normal_run_does_not_latch_with_default_limit():
    """A normal bear scenario does not trigger the kill switch with default limit."""
    # Normal bear has PnL around -300k, which is above -500k
    m = run_backtest(
        BacktestConfig(
            scenario_name="bear",
            seed=42,
            max_loss_limit_ticks=500_000
        )
    )
    assert m.kill_switch_latched is False
    assert m.kill_switch_at_tick == -1