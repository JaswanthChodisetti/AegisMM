# Problem 3 – Automated Market-Making Agent

## Candidate Information
- **Candidate Name:** Jaswanth Chodisetti
- **Institution & Roll Identifier:** VIT-AP University | 23BCE7065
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
1. **FixedSpreadStrategy (Baseline):** Posts symmetric quotes at `mid ± spread/2`, providing symmetric quotes around the current mid-price.
2. **AdaptiveStrategy (Primary):** Inventory-skewed quotes with volatility-adjusted spreads.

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
- **T4 (Backtest Runner):** Deterministic simulation across 8 scenarios × 10 seeds × 2 strategies = 160 experiments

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

**Environment:** Python 3.13.5 container, 8 scenarios, no fees, starting cash 10,000,000, kill-switch limit 500,000 ticks.

**Seed 42, net PnL (ticks):**

| Scenario | Fixed | Adaptive |
|---|---|---:|
| normal | -16,387 | -6,292 |
| bull | 279,613 | 35,007 |
| bear | -312,387 | -43,108 |
| high_volatility | -192,202 | -11,499 |
| crash | -1,218,496 (latched at tick 269) | -272,690 |
| rally | 3,580,013 | 690,235 |
| thin_liquidity | -3,155 | -1,330 |
| toxic_informed_flow | -54,258 | -15,477 |

**10 seeds (42, 123, 456, 789, 101112, 1–5), mean ± sample std (ticks):**

| Scenario | Fixed | Adaptive |
|---|---|---:|
| normal | 3,453 ± 13,000 | -806 ± 7,944 |
| bull | 286,207 ± 67,354 | 25,663 ± 38,344 |
| bear | -288,384 ± 68,788 | -13,855 ± 35,196 |
| high_volatility | -151,278 ± 252,673 | -43,303 ± 49,269 |
| crash | -1,414,651 ± 341,278 | -45,875 ± 262,897 |
| rally | 3,559,050 ± 86,627 | 466,379 ± 694,511 |
| thin_liquidity | 267 ± 3,194 | 1,120 ± 3,167 |
| toxic_informed_flow | -15,434 ± 34,960 | -7,923 ± 11,119 |

**Kill-switch activation:**
- Normal: Fixed 0/10, Adaptive 0/10
- Bull: Fixed 0/10, Adaptive 0/10
- Bear: Fixed 0/10, Adaptive 0/10
- High volatility: Fixed 1/10 (seed 4), Adaptive 0/10
- Crash: Fixed 10/10, Adaptive 0/10
- Rally: Fixed 0/10, Adaptive 1/10 (seed 5 at tick 249)
- Thin liquidity: Fixed 0/10, Adaptive 0/10
- Toxic informed flow: Fixed 0/10, Adaptive 0/10

**Totals:** Fixed 11/80, Adaptive 1/80.

Adaptive reduces the magnitude of the mean Crash loss by 96.8% compared with Fixed across the 10-seed benchmark. Fixed achieves higher mean P&L in 3/8 scenarios (Normal, Bull, Rally), while Adaptive achieves higher mean P&L in 5/8 scenarios (Bear, High Volatility, Crash, Thin Liquidity, Toxic Informed Flow).

**Test Results:** 233 tests pass, golden fixtures unchanged, ruff clean.

### Kill-Switch Execution Order & Behavior

**Configuration:** `max_loss_limit_ticks = 500,000` (5% of $10M starting cash). The kill switch is **sticky** — once latched, it remains latched for the remainder of the run.

**Per-Tick Execution Order:**
Each tick proceeds in the following sequence:

1. **Mid Price Update:** `mid += move_at(tick)` — price movement from scenario volatility path.
2. **Markout Resolution** (Adaptive only, if `use_markout=True`): `markout.on_tick()` and `strategy.on_markout()` for adverse fill counting.
3. **Kill Switch Check** (lines 261-273 of `runner.py`):
   - Calculate `pnl_now = realized_pnl + unrealized_pnl(symbol, max(0, mid))`.
   - If `pnl_now <= -max_loss_limit_ticks`:
     - Loop over `mm_resting` and call `engine.cancel(oid)` for each — **synchronous cancellation**.
     - `mm_resting.clear()` — list emptied immediately.
     - `kill_latched = True`, `kill_latch_tick = tick` — latch state set.
4. Liquidity Withdrawal (regime shift handling).
5. **Strategy Decision Point** (line 290):
   - `decisions = [] if kill_latched else strategy.on_book(snapshot)`.
   - **Exact suppression:** Returns empty list when latched, preventing any strategy-generated orders.
6. Decision Execution: submit/cancel orders.
7. **Flow Arrival Events** (lines 300-350):
   - Flow orders submitted with probability `arrival_rate_bps` (IOC market orders).
   - Fills tracked and maker fills delivered via `strategy.on_fill()`.
   - **Post-latch behavior:** No matching MM resting orders exist (cancelled in step 3), so flow orders cannot fill against MM.
   - **Quote Refresh** (lines 355-376): Nested inside flow arrival block; submits new MM quotes at probability `quote_rate_bps` and refreshes existing quotes. Guarded by `if not kill_latched` to prevent orders after latching.
8. Random Cancel (lines 378-382):
   - Random cancellation of resting MM orders at probability `cancel_rate_bps`.
9. Inventory/Spread/P&L Tracking (lines 384-392).

**Key Properties:**
- **Kill Switch Triggers Before Flow:** The kill switch check (step 3) occurs before flow arrival processing (step 7). In the latch tick, all orders are cancelled before any new fills can occur, ensuring no maker fills are generated post-latch.
- **Synchronous Order Cancellation:** All tracked MM resting orders are cancelled through `engine.cancel()` before flow-arrival processing. Post-latch, there are no resting MM orders for new fills to match against.
- **No Alternate Submission Paths:** Three guards ensure zero order generation after latching:
  - Guard 1: `decisions = []` when `kill_latched`.
  - Guard 2: `if not kill_latched` before quote refresh in flow block.
  - Guard 3: No other order submission code paths exist.
- **Rate Separation:** `arrival_rate_bps` controls entry into flow-arrival processing. Within that block, `quote_rate_bps` controls quote-refresh probability. These are separate configuration parameters, but quote refresh is not an independent top-level event.
- **Engine Continues Running:** The simulator continues processing flow, mid moves, and tracking metrics until scenario duration ends. Final P&L uses the **final mid price** at end of simulation, not the latch tick.
- **Final Metrics:** Calculated from ledger at simulation completion: `gross_pnl = unrealized(@final_mid) + realized - fees + rebates`.

---

---

## 7. Trade-Off Analysis & Scalability Limits

**Strengths of AdaptiveStrategy:**
- 96.8% loss reduction in crash scenarios
- Superior downside protection in volatile markets
- Lower mean loss than Fixed in the toxic informed-flow benchmark

**Trade-offs:**
- Produces lower mean P&L than Fixed in Bull and Rally scenarios
- Higher seed-to-seed variability in the Rally scenario (Adaptive standard deviation: 694,511 ticks; Fixed: 86,627 ticks)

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
- Verification: All 233 tests pass, golden fixtures unchanged

**Human Review:** Final code review and verification of all metrics against source files.

---
