# Problem 3 – Automated Market-Making Agent

**Candidate Name:** Jaswanth Chodisetti

**Institution & Roll Identifier:** VIT-AP University | 23BCE7065

**GitHub Repository Link:** https://github.com/JaswanthChodisetti/aegismm.git

**Target Commit Hash:** `[PLACEHOLDER: final frozen SHA]`

## 1. Problem Definition

Build an automated market-making agent that provides continuous liquidity in a simulated limit order book across volatile regimes, controlling inventory risk and surviving adverse selection. Execution must be deterministic with integer-only arithmetic.

## 2. Solution Approach with Use Case

**Use case:** a market maker quoting an equity during a black-swan (crash) event.

Pipeline: Market Data → Strategy → RiskEngine → Exchange Engine → Ledger → P&L. RiskEngine enforces position limits, order-size caps and gross-exposure limits before any order reaches the exchange.

- **FixedSpreadStrategy (baseline):** symmetric quotes at `mid ± spread/2`.
- **AdaptiveStrategy (primary):** inventory-skewed quotes with volatility-adjusted spreads.

**Trade-off:** Adaptive gives up some Bull/Rally upside for downside protection.

## 3. User Interface Design

Headless CLI agent; no interactive UI. Run `python scripts/demo.py` or `python scripts/run_experiments.py`. `compare_strategies()` in `aegismm.backtest.runner` runs all 8 scenarios and returns a metrics dict. JSON/CSV metrics are written to `docs/experiments/`.

## 4. System Architecture & Technical Approach

- **T0 Core types:** immutable `Order`, `Fill`, `MarketState` with strict validation.
- **T1 Exchange engine:** price-time-priority LOB, STP, fee/rebate schedule.
- **T2 Risk engine:** pre-trade position/exposure limits and kill switch.
- **T3 Strategies:** FixedSpread and Adaptive (inventory-aware quoting).
- **T4 Backtest runner:** deterministic simulation, 8 scenarios × 10 seeds × 2 strategies = 160 experiments.

Also: seeded RNG, FIFO lot accounting, spread/mid-price clamping.

## 5. Invariants, Concurrency & Edge Conditions

**Invariants:**
1. Cash conservation (participants): Σ cash = Σ starting cash − fees + rebates.
2. Position conservation: Σ net position = 0 across participants.
3. No crossed quotes (`bid < ask`).
4. No overfills (`filled ≤ order_quantity`).
5. Identical seeds produce identical `state_hash()`.

**Edge cases handled:** empty book → `spread_ticks=0` sentinel; negative mid clamped to 0 for P&L; crossed book → strategy returns no orders; missing market data → early return.

**Concurrency:** single-threaded, deterministic.

**Kill switch:** `max_loss_limit_ticks = 500,000` (5% of 10,000,000 starting cash); sticky once latched. Per-tick order:
1. Mid price update.
2. Markout resolution (Adaptive, if enabled).
3. Kill-switch check: if realized + unrealized P&L (mid clamped ≥ 0) ≤ −limit, synchronously cancel all tracked MM resting orders and latch.
4. Liquidity withdrawal (regime shift).
5. Strategy decisions: empty list when latched.
6. Flow arrival (IOC market orders) and fills; quote refresh is guarded by `not kill_latched`.
7. Random cancels; P&L tracking.

The check precedes flow, so no MM resting orders exist for post-latch fills. Final P&L is marked at the final mid, not the latch-tick mid.

## 6. Empirical Benchmarks & Performance Metrics

**Environment:** Python 3.13.5 container; 8 scenarios; no fees; starting cash 10,000,000; kill limit 500,000 ticks. Net P&L in ticks. Ten seeds (42, 123, 456, 789, 101112, 1–5): mean ± sample std. F/A = Fixed/Adaptive. Values are author-reported experiment outputs.

| Scenario | Fixed | Adaptive | Kills F/A (of 10) | Seed 42 F/A |
|---|---|---|---|---|
| normal | 3,453 ± 13,000 | -806 ± 7,944 | 0/0 | -16,387/-6,292 |
| bull | 286,207 ± 67,354 | 25,663 ± 38,344 | 0/0 | 279,613/35,007 |
| bear | -288,384 ± 68,788 | -13,855 ± 35,196 | 0/0 | -312,387/-43,108 |
| high_volatility | -151,278 ± 252,673 | -43,303 ± 49,269 | 1/0 | -192,202/-11,499 |
| crash | -1,414,651 ± 341,278 | -45,875 ± 262,897 | 10/0 | -1,218,496/-272,690 |
| rally | 3,559,050 ± 86,627 | 466,379 ± 694,511 | 0/1 | 3,580,013/690,235 |
| thin_liquidity | 267 ± 3,194 | 1,120 ± 3,167 | 0/0 | -3,155/-1,330 |
| toxic_informed_flow | -15,434 ± 34,960 | -7,923 ± 11,119 | 0/0 | -54,258/-15,477 |

Latches: High volatility Fixed seed 4; Rally Adaptive seed 5 (tick 249); Crash Fixed seed 42 (tick 269). Totals: Fixed 11/80, Adaptive 1/80.

Adaptive reduces mean Crash loss magnitude by 96.8% versus Fixed. Fixed has higher mean P&L in 3/8 scenarios (Normal, Bull, Rally); Adaptive in 5/8 (Bear, High Volatility, Crash, Thin Liquidity, Toxic Informed Flow).

**Test status (author-reported; not re-run here):** 233 tests pass, golden fixtures unchanged, ruff clean.

## 7. Trade-Off Analysis & Scalability Limits

**Trade-offs:** lower mean P&L than Fixed in Bull and Rally; higher Rally seed variability (Adaptive std 694,511 vs Fixed 86,627).

**Limitations:** single symbol (SIM-1); no latency modeling; tournament protocol not yet provided by organizers.

**Scalability:** multi-asset requires cross-asset position aggregation; real-time latency requires event scheduling.

## 8. AI Assistance Audit Log

**AI tool:** Claude Code (implementation, tests, bug diagnosis). **Testing library:** Hypothesis (property-based invariant tests).

**Verified example:** AI proposed `spread_ticks=-1` as the empty-book sentinel in `market_state_from_book()`. `MarketState.__post_init__` requires non-negative spread, and tests showed `ValueError`. Fix: `spread_ticks=0`; the suite then passed (author-reported).

**Human review:** final code review and verification of all metrics against source files.