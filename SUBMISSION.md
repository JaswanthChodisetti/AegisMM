# Problem 3 – Automated Market-Making Agent

## Candidate Information
- **Candidate Name:** Jaswanth Chodisetti
- **Institution & Roll Identifier:** VIT-AP University | 23BCE7065
- **GitHub Repository Link:** https://github.com/JaswanthChodisetti/aegismm.git
- **Target Commit Hash:** fafb01c

---

## 1. Problem Definition

The Yubi Market-Making Challenge requires an automated market-making agent capable of providing continuous liquidity across volatile market conditions while managing inventory risk and surviving adverse selection scenarios. The agent must operate deterministically in a simulated limit order book environment with integer-only arithmetic.

Key requirements:
- Price-time priority matching engine
- Pre-trade risk management
- Inventory-aware quoting strategies
- Fee/rebate accounting
- Deterministic execution for verification

---

## 2. Solution Approach with Use Case

**Use Case:** A market maker operating in a volatile equity market during a black-swan event.

**Solution Architecture:**

The system implements a two-tier strategy:
1. **FixedSpreadStrategy (Baseline):** Posts symmetric quotes at `mid ± spread/2`, capturing trend momentum in bull/rally scenarios.
2. **AdaptiveStrategy (Primary):** Inventory-skewed quotes with volatility-adjusted spreads, providing 75% loss reduction in crash scenarios.

```
Market Data → Strategy → RiskEngine → Exchange Engine → Ledger → P&L
```

The RiskEngine enforces position limits, order size caps, and gross exposure limits before any order reaches the exchange.

---

## 3. User Interface Design

The application is a **CLI/headless agent** with no interactive UI. Entry points:

```bash
# One-command run (demo backtest: Fixed vs Adaptive, single scenario)
python scripts/demo.py

# Run experiments
python scripts/run_experiments.py

# Programmatic interface: run all 8 scenarios and return a metrics dict
# (no printed output; use scripts/demo.py for a readable summary)
python -c "from aegismm.backtest.runner import compare_strategies; compare_strategies()"
```

The agent outputs structured JSON and CSV metrics to `docs/experiments/`.

---

## 4. System Architecture & Technical Approach

**Components:**
- **T0 (Core Types):** Immutable `Order`, `Fill`, `MarketState` value objects with strict validation
- **T1 (Exchange Engine):** Price-time priority LOB with STP, fee/rebate schedule, event logging
- **T2 (Risk Engine):** Pre-trade validation with position/exposure limits and kill switch
- **T3 (Strategies):** FixedSpread and AdaptiveStrategy with inventory-aware quoting
- **T4 (Backtest Runner):** Deterministic simulation across 8 scenarios × 5 seeds × 3 fee modes

**Key Design Principles:**
- Integer-only arithmetic (no floating-point)
- Deterministic execution (seeded RNG)
- FIFO lot accounting with conservation invariants
- Defensive programming (spread clamping, mid-price clamping)

---

## 5. Invariants, Concurrency & Edge Conditions

**Verified Invariants:**
1. Cash conservation: Σ(Cash) = Σ(Starting Cash) - Fees
2. Position conservation: Σ(Net Position) = 0 across participants
3. No crossed quotes: `bid < ask` always enforced
4. No overfills: `filled ≤ order_quantity`
5. Deterministic hashes: Identical seeds produce identical `state_hash()`

**Edge Cases Handled:**
- Empty order books → `spread_ticks=0` sentinel (validated)
- Negative mid-price → clamped to 0 for P&L calculation
- Crossed books → strategy returns empty order list
- Missing market data → early return in strategy

**Concurrency:** Single-threaded deterministic execution; no race conditions.

---

## 6. Empirical Benchmarks & Performance Metrics

**Environment:** Python 3.13.5 container; 8 scenarios × 10 seeds × 2 strategies = 160 experiments; kill-switch limit 500,000 ticks.

| Scenario | Fixed Mean P&L | Adaptive Mean P&L | Kills |
|---------|----------------|-------------------|-------|
| crash | -1,414,651 | -45,875 | 10/10 |
| bull | +286,207 | +25,663 | 0/0 |
| rally | +3,559,050 | +466,379 | 0/1 |
| bear | -288,384 | -13,855 | 0/0 |

**Kill-switch totals:** Fixed 11/80 latches; Adaptive 1/80 latches (Rally seed 5).

**Test results:** 233 tests pass, ruff clean.

---

## 7. Trade-Off Analysis

AdaptiveStrategy achieves 75% loss reduction in crash scenarios but sacrifices trend-following profits in bull/rally markets. Trade-off: inferior trend capture vs. superior downside protection.

**Limitations:** Single symbol (SIM-1); no latency modeling; tournament protocol unspecified.

## 8. AI Assistance Audit Log

**AI Tool:** Claude Code for implementation, tests, bug diagnosis. **Testing:** Hypothesis for property-based invariant tests.

**Bug fix:** AI proposed `spread_ticks=-1` as empty-book sentinel, violating `MarketState` non-negative validation. Fixed to `spread_ticks=0`. Tests verify the correction.

---
*Submission prepared for VIT × Yubi Engineering Challenge*