# Problem 3 – Adversarial Market-Making Agent (AegisMM)

**Candidate Name:** Jaswanth Chodisetti
**Institution & Roll Identifier:**  VIT-AP UNIVERSITY | 23BCE7065
**GitHub Repository Link:** https://github.com/JaswanthChodisetti/AegisMM
**Target Commit Hash:** fafb01c49c7eafa0967dac06a084b59c99d46781

## 1. Problem Definition

Build an automated market maker that quotes continuously in a simulated limit order book, controls inventory and loss, and stays robust in volatile, trending and informed-flow regimes, using integer ticks and seeded replay.

## 2. Solution Approach with Use Case

Use case: quoting one symbol (SIM-1) through a crash.

1. A scenario and seed define a deterministic event stream.
2. The strategy sees a book snapshot and returns quote/cancel decisions.
3. The risk engine validates every order (position, size, exposure).
4. The exchange matches by price-time priority; fills update the FIFO ledger and reach the strategy.
5. A kill switch stops new quoting once PnL ≤ −500,000 ticks (5% of starting cash), for both strategies.

Trade-offs: Fixed is simple and captures trends but carries unhedged inventory. Adaptive skews quotes by inventory and widens spreads with volatility, cutting downside losses but giving up trend profit. Integer ticks give exact reproducibility but no sub-tick pricing.

## 3. User Interface Design

CLI only: `make run` builds the Docker image and prints a Fixed-vs-Adaptive table; benchmarks write JSON/CSV.

## 4. System Architecture & Technical Approach

Tiers: T0 types, order state machine, FIFO ledger; T1 limit order book (price-time priority, fees, self-trade prevention); T2 pre-trade risk and kill switch; T3 strategies; T4 backtest harness.

Adaptive shifts its reference price against inventory and scales spread with volatility. Runtime is standard-library only; dev tools and the Docker base image are pinned.

Not implemented: microprice, Avellaneda–Stoikov reservation price, order-flow imbalance, jump guard, cooldown. No adverse-selection defence is claimed.

## 5. Invariants, Concurrency & Edge Conditions

Invariants (233 tests, including Hypothesis property tests):
- Cash conserved (starting cash − fees); net position sums to zero.
- Resting orders never cross; fills never exceed order quantity.
- Same seed ⇒ same state hash.
- Ledger ignores duplicate fill IDs.
- Strategy inventory equals ledger inventory (regression test, first 10 fills).
- Kill switch is sticky once latched.

Concurrency: single-threaded loop.

Edge cases tested: empty, one-sided and crossed books; negative mid; missing data; forced-loss run latches; normal run does not.

## 6. Empirical Benchmarks

Environment: Python 3.13.5 container, 8 scenarios, [FEE MODE], starting cash 10,000,000, kill-switch limit 500,000.

Seed 42, net PnL (ticks):

| Scenario | Fixed | Adaptive |
|---|---:|---:|
| normal | -16,387 | -6,292 |
| bull | 279,613 | 35,007 |
| bear | -312,387 | -43,108 |
| high_volatility | -192,202 | -11,499 |
| crash | -1,218,496 (latched, tick 269) | -272,690 |
| rally | 3,580,013 | 690,235 |
| thin_liquidity | -3,155 | -1,330 |
| toxic_informed_flow | -54,258 | -15,477 |

10 seeds, PnL mean ± std (ticks):

| Scenario | Fixed | Adaptive |
|---|---:|---:|
| normal | [FILL] | 1,144 ± 7,930 |
| bull | [FILL] | 33,162 ± 35,176 |
| bear | [FILL] | -20,052 ± 30,429 |
| high_volatility | [FILL] | -10,854 ± 36,866 |
| crash | [FILL] | -157,223 ± 149,656 |
| rally | [FILL] | 552,789 ± 766,846 |
| thin_liquidity | [FILL] | 679 ± 2,650 |
| toxic_informed_flow | [FILL] | -13,417 ± 8,161 |

On seed 42 Adaptive loses less than Fixed in 6 of 8 scenarios (the downside ones) and earns far less in bull and rally. In crash its loss is about 78% smaller. It still loses money in 6 of 8 scenarios. Several 10-seed means lie within one std of zero; conclusions are indicative.

## 7. Trade-Off Analysis & Scalability Limits

Trade-offs: exactness and determinism (integers, single thread) over throughput; simplicity over predictive edge. The kill switch halts quoting but does not flatten inventory, so Fixed's crash loss exceeded the 500,000 limit.

Bottlenecks at 10×: the Python per-order book and single-threaded loop make runtime grow linearly with seeds × scenarios; one symbol; no latency model; tournament protocol unvalidated. Remediation: process pool across seeds, Rust/C++ matching core, per-symbol sharding, flatten-on-latch, simulated latency, and an adapter once the protocol is published.

## 8. AI Assistance Audit Log

Tools: Claude (chat) for planning; Claude Code for implementation.

Flaw 1: the AI-built AdaptiveStrategy never received fill callbacks, so inventory stayed 0 and the toxicity counter never updated. An instrumented audit exposed it. Fix: deliver each fill once, de-duplicate by fill ID, add regression tests.

Flaw 2: Claude Code set the max-loss default to 1 tick, latching within 13 ticks in all 8 scenarios and invalidating Adaptive's results. A latch table with the limit enabled and disabled exposed it; I replaced it with a 500,000-tick limit for both strategies.
