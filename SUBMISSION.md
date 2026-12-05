# Problem 3 – Automated Market-Making Agent

## Candidate Information
- **Candidate Name:** Jaswanth Chodisetti
- **Institution & Roll Identifier:** Individual Contributor
- **GitHub Repository Link:** https://github.com/JaswanthChodisetti/aegismm.git
- **Target Commit Hash:** fafb01c49c7eafa0967dac06a084b59c99d46781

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

**Verified Results (Seed 42, No-Fees):**

| Scenario | Fixed P&L | Adaptive P&L | Adaptive Winner |
|---------|----------|--------------|-----------------|
| crash | -1,478,405 | -364,500 | ✅ 75.3% loss reduction |
| bear | -312,387 | -63,377 | ✅ |
| high_volatility | -192,202 | -44,822 | ✅ |
| normal | -16,387 | -2,771 | ✅ |
| thin_liquidity | -3,155 | -705 | ✅ |
| toxic_informed_flow | -54,258 | -8,908 | ✅ |
| **Totals** | - | - | **6/8 scenarios** |

**Multi-Seed Aggregate (5 seeds):** Adaptive wins 6/8 scenarios.

**10-Seed Benchmark (Adaptive, Mean ± Std):**

| Scenario | PnL Mean | PnL Std | Sharpe Mean | Sharpe Std | MaxDD Mean | MaxDD Std | FillRate Mean | FillRate Std |
|---------|----------|---------|-------------|------------|------------|-----------|---------------|--------------|
| normal | 263 | 5,758 | 0.0655 | 0.0757 | 2,953 | 3,844 | 0.188 | 0.106 |
| bull | 22,492 | 36,529 | 0.0470 | 0.0980 | 7,422 | 7,858 | 0.219 | 0.285 |
| bear | 38,827 | 39,192 | 0.0851 | 0.0691 | 4,653 | 9,442 | 0.194 | 0.130 |
| high_volatility | 21,340 | 45,298 | 0.0184 | 0.0566 | 33,513 | 36,315 | 0.151 | 0.093 |
| crash | 85,022 | 246,114 | 0.0730 | 0.0605 | 43,887 | 126,576 | 0.188 | 0.106 |
| rally | -208,717 | 600,616 | -0.0202 | 0.1152 | 312,566 | 451,665 | 0.188 | 0.106 |
| thin_liquidity | 1,230 | 2,120 | 0.0381 | 0.0789 | 2,304 | 2,321 | 0.660 | 0.274 |
| toxic_informed_flow | 1,192 | 3,328 | 0.0143 | 0.0560 | 3,158 | 3,691 | 0.121 | 0.069 |

**Test Results:** 232 tests pass, all golden fixtures unchanged, ruff clean.

---

## 7. Trade-Off Analysis & Scalability Limits

**Strengths of AdaptiveStrategy:**
- 75% loss reduction in crash scenarios
- Superior downside protection in volatile markets
- Better adverse selection handling

**Trade-offs:**
- Sacrifices trend-following profits in bull/rally markets (-79% lower P&L)
- Higher volatility in trending regimes

**Known Limitations:**
- Single symbol (SIM-1)
- No latency modeling
- Tournament protocol not yet provided by organizers

**Scalability Limits:**
- Multi-asset would require cross-asset position aggregation
- Real-time latency would need event-scheduling

---

## 8. AI Assistance Audit Log

**AI Tools Used:**
1. **Claude Code:** Core implementation, test development, bug diagnosis
2. **Hypothesis:** Property-based testing for invariants

**Verified Example:**
- AI initially proposed `spread_ticks=-1` for empty-book sentinel in `market_state_from_book()`
- `MarketState.__post_init__` validation requires non-negative spread
- Test suite demonstrated `ValueError` for negative spread
- Fix: Changed to `spread_ticks=0` (valid sentinel value)
- Verification: All 232 tests pass, golden fixtures unchanged

**Human Review:** Final code review and verification of all metrics against source files.

---

## OUTSTANDING ITEMS

- [ ] Official Problem Title (search repo for official title)
- [ ] Tournament Protocol Specification (not yet provided by organizers)
- [ ] Reviewer access to repository (public vs private)