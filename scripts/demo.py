#!/usr/bin/env python3
"""Demo script: run a quick backtest comparison between strategies.

Usage:
    python scripts/demo.py              # Default: normal scenario, seed 42
    python scripts/demo.py --scenario crash --seed 123

This produces a brief summary of performance metrics side-by-side.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure aegismm can be imported
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aegismm.backtest.runner import BacktestConfig, run_backtest
from aegismm.exchange.fees import FeeConfig


def main():
    parser = argparse.ArgumentParser(
        description="Quick backtest demo comparing Fixed vs Adaptive strategies"
    )
    parser.add_argument(
        "--scenario",
        default="normal",
        help="Market scenario: normal, bull, bear, crash, rally, "
             "high_volatility, thin_liquidity, toxic_informed_flow",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for scenario path",
    )
    parser.add_argument(
        "--fees",
        choices=["none", "standard", "high"],
        default="none",
        help="Fee configuration",
    )
    args = parser.parse_args()

    fee_map = {
        "none": None,
        "standard": FeeConfig(maker_rate_bps=-1, taker_rate_bps=5),
        "high": FeeConfig(maker_rate_bps=0, taker_rate_bps=10),
    }

    print(f"\n{'=' * 60}")
    print(f"AegisMM Backtest Demo: {args.scenario} (seed={args.seed}, fees={args.fees})")
    print(f"{'=' * 60}\n")

    # Run Fixed strategy
    print("Running FixedSpreadStrategy...")
    fixed_cfg = BacktestConfig(
        scenario_name=args.scenario,
        seed=args.seed,
        strategy_type="fixed",
        fees=fee_map[args.fees],
    )
    fixed_metrics = run_backtest(fixed_cfg)
    fixed_summary = fixed_metrics.summary()

    # Run Adaptive strategy
    print("Running AdaptiveStrategy...")
    adaptive_cfg = BacktestConfig(
        scenario_name=args.scenario,
        seed=args.seed,
        strategy_type="adaptive",
        fees=fee_map[args.fees],
    )
    adaptive_metrics = run_backtest(adaptive_cfg)
    adaptive_summary = adaptive_metrics.summary()

    # Print comparison table
    print(f"\n{'Metric':<25} {'Fixed':>12} {'Adaptive':>12}")
    print("-" * 50)

    def fmt(v):
        return f"{v:,}"

    data = [
        ("Net P&L (ticks)",
         fixed_summary["net_pnl_ticks"],
         adaptive_summary["net_pnl_ticks"]),
        ("Gross P&L (ticks)",
         fixed_summary["gross_pnl_ticks"],
         adaptive_summary["gross_pnl_ticks"]),
        ("Max Drawdown",
         fixed_summary["max_drawdown_ticks"],
         adaptive_summary["max_drawdown_ticks"]),
        ("Avg Inventory",
         fixed_summary["avg_inventory"],
         adaptive_summary["avg_inventory"]),
        ("Fills",
         fixed_summary["fills"],
         adaptive_summary["fills"]),
        ("Adverse Fills",
         fixed_summary["adverse_fills"],
         adaptive_summary["adverse_fills"]),
        ("Avg Spread (ticks)",
         fixed_summary["avg_spread_ticks"],
         adaptive_summary["avg_spread_ticks"]),
    ]

    for name, f, a in data:
        print(f"{name:<25} {fmt(f):>12} {fmt(a):>12}")

    # Winner determination
    if adaptive_summary["net_pnl_ticks"] > fixed_summary["net_pnl_ticks"]:
        winner = "AdaptiveStrategy"
    elif fixed_summary["net_pnl_ticks"] > adaptive_summary["net_pnl_ticks"]:
        winner = "FixedSpreadStrategy"
    else:
        winner = "Tie"

    print(f"\n>>> Winner (Net P&L): {winner}")

    total_fees_fixed = fixed_summary["total_fees_payable"]
    total_fees_adaptive = adaptive_summary["total_fees_payable"]

    print(f"\nFees: {args.fees.upper()} mode")
    if args.fees != "none":
        print(f"  Fixed:  {total_fees_fixed:,} fees payable")
        print(f"  Adaptive: {total_fees_adaptive:,} fees payable")

    print(f"\n{'=' * 60}\n")


if __name__ == "__main__":
    main()