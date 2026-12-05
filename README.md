# AegisMM — Adversarial Market-Making System

**ONE-COMMAND RUN:** `make run` (builds Docker image, runs demo comparison)

Docker workflow:
```bash
make run   # builds aegismm image (if needed) and runs scripts/demo.py
```

For local evaluation without Docker:
```bash
python scripts/demo.py
```

AegisMM is an inventory-aware, risk-gated quantitative market-making engine designed for execution under adverse selection and volatile market conditions.

Built for integer-only arithmetic, complete determinism, zero floating-point drift, and strict FIFO lot accounting.

---

## 🏛️ System Architecture

```
                  ┌───────────────────────────────┐
                  │    BookSnapshot / MarketData  │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │    Market-Making Strategy     │
                  │ (FixedSpread / AdaptiveMM)    │
                  └──────────────┬────────────────┘
                                 │ Order / Cancel Decisions
                                 ▼
                  ┌───────────────────────────────┐
                  │       Risk Engine (T2)        │
                  │   (Limits / Kill Switch)      │
                  └──────────────┬────────────────┘
                                 │ Approved Orders
                                 ▼
                  ┌───────────────────────────────┐
                  │    Exchange Engine (T1 LOB)   │
                  │ (Price-Time / FIFO Ledger)    │
                  └───────────────────────────────┘
```

The system is structured in modular tiers:
* **T0 — Core Types & Ledger:** Immutable value objects, explicit order state machine (`lifecycle.py`), and exact FIFO lot accounting (`ledger.py`).
* **T1 — Exchange Simulator:** Price-time priority matching engine (`engine.py`, `book.py`) with fee/rebate schedule, self-trade prevention (STP), and event logging.
* **T2 — Risk Engine:** Pre-trade validation layer enforcing max position, order size, gross exposure, and latched kill switch.
* **T3 — Adaptive Strategy:** Inventory-skewed, volatility-adjusted market maker with toxicity awareness.
* **T4 — Backtesting Harness:** Deterministic simulation engine across 8 scenarios, 5 seeds, and 3 fee structures.

---

## 🚀 Quick Start & Environment Setup

### Prerequisites
* Python >= 3.11
* standard `venv`

### Installation

```bash
# From repository root
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### Quick Evaluation

```bash
# Run demo evaluation (comparing Fixed vs Adaptive strategies, one scenario)
python scripts/demo.py

# Programmatic interface: run all 8 scenarios and return a metrics dict
# (no printed output; use scripts/demo.py for a readable summary)
python -c "from aegismm.backtest.runner import compare_strategies; compare_strategies()"
```

---

## 🧪 Running Tests & Audits

### 1. Run Complete Test Suite (233 Tests)
Runs all unit tests, property-based invariant tests (Hypothesis), T1 golden scenarios, and regression tests:

```bash
pytest
```

Output: `233 passed in ~5s`

### 2. Run Specific Test Suites

```bash
# Unit tests (T0 - T4)
pytest tests/unit/

# Property-based invariants (Hypothesis)
pytest tests/invariants/

# Golden scenario regression tests (T1 8 scenarios)
pytest tests/golden/

# Regression tests
pytest tests/regression/
```

### 3. Run Code Quality & Linting

```bash
ruff check src/ tests/
```

---

## 📊 Running Backtest Experiments

Execute the full multi-scenario, multi-seed experiment suite:

```bash
python scripts/run_experiments.py
```

This runs:
* 8 Market Scenarios: `normal`, `bull`, `bear`, `high_volatility`, `crash`, `rally`, `thin_liquidity`, `toxic_informed_flow`
* 5 Random Seeds: `42`, `123`, `456`, `789`, `101112`
* 3 Fee Modes: `no_fees`, `standard_fees` (Maker: -1 bps, Taker: 5 bps), `high_fees` (Taker: 10 bps)

Outputs generated in `docs/experiments/`:
* `experiment_results.json`: Full nested execution records
* `experiment_results.csv`: Tabular metric outputs for analysis
* `EXPERIMENT_SUMMARY.md`: Human-readable performance comparison report

---

## 📈 Experiment Summary & Key Insights

### Seed 42, No-Fees Results

| Scenario | Fixed Net PnL | Adaptive Net PnL | Fixed Max DD | Adaptive Max DD | Winner |
|:---|---:|---:|---:|---:|:---:|
| `normal` | -16,387 | -2,771 | 20,868 | 6,486 | Adaptive |
| `bull` | +279,613 | +66,449 | 1,628 | 116,643 | Fixed |
| `bear` | -312,387 | -63,377 | 314,722 | 97,819 | Adaptive |
| `high_volatility` | -192,202 | -44,822 | 457,950 | 67,166 | Adaptive |
| `crash` | -1,478,405 | -364,500 | 1,481,480 | 369,646 | Adaptive (**75% loss reduction**) |
| `rally` | +3,580,013 | +1,250,661 | 11,544 | 1,385,791 | Fixed |
| `thin_liquidity` | -3,155 | -705 | 5,076 | 564 | Adaptive |
| `toxic_informed_flow` | -54,258 | -8,908 | 57,876 | 19,981 | Adaptive |

**Note:** "Winner" means higher net P&L. In negative P&L scenarios (bear, crash), higher net P&L means smaller losses. AdaptiveStrategy has significantly larger max drawdowns in bull and rally (116,643 and 1,385,791 ticks respectively) compared to FixedSpreadStrategy (1,628 and 11,544 ticks), reflecting its risk-managed inventory stance that trades trend capture for reduced volatility exposure.

### Multi-Seed Aggregate (5 seeds each: 42, 123, 456, 789, 101112)

| Scenario | Fixed Wins | Adaptive Wins | Winner |
|:---|---:|---:|:---:|
| `normal` | 2/5 | 3/5 | Adaptive |
| `bull` | 5/5 | 0/5 | Fixed |
| `bear` | 0/5 | 5/5 | Adaptive |
| `crash` | 0/5 | 5/5 | Adaptive |
| `high_volatility` | 1/5 | 4/5 | Adaptive |
| `rally` | 5/5 | 0/5 | Fixed |
| `thin_liquidity` | 2/5 | 3/5 | Adaptive |
| `toxic_informed_flow` | 2/5 | 3/5 | Adaptive |

**AdaptiveStrategy wins 6/8 scenarios overall**, demonstrating superior risk management in volatile/downside markets.

### Key Takeaways
1. **Volatile / Adverse Markets:** AdaptiveStrategy excels in crash, bear, high_volatility, and toxic_informed_flow scenarios, reducing max drawdowns and losses through dynamic inventory shading and spread widening.
2. **Strong Trend Markets:** FixedSpreadStrategy captures higher profits in bull/rally scenarios by passively following trends. AdaptiveStrategy sacrifices trend profits to avoid toxic inventory accumulation.

---

## 🔒 Tournament Adapter Policy

Per instructions, no speculative or invented tournament interfaces, RPC protocols, or scoring wrappers are included. The engine exposes clean Python protocols (`aegismm.core.protocols`) so that an official tournament adapter can be plugged in directly once the exact specification is published.

---

## 📁 Key Documentation Files

* `docs/ARCHITECTURE.md`: Technical architecture and system design details.
* `docs/T1_NOTES.md`: Exchange simulator specification & state hashing notes.
* `docs/T2_NOTES.md`: Risk engine design & validation invariants.
* `docs/experiments/EXPERIMENT_SUMMARY.md`: Full experimental analysis.
* `docs/KNOWN_LIMITATIONS.md`: Known system boundaries and future extension points.