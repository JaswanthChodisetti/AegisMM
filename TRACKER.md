# AegisMM — Milestone Tracker

Status legend: `[ ]` not started · `[~]` in progress · `[x]` done.

## Milestones

- [x] **T0 — Project foundation** (done 2026-12-04)
  - [x] Repository initialized, src-based layout, pinned dependencies
  - [x] Core frozen value types: `Order`, `Fill`, `Quote`, `Trade`,
    `BookSnapshot`, `MarketState`, `RiskVerdict`, plus `Level` and
    `Cancel`
  - [x] Core protocols: `Strategy`, `Exchange`, `RiskCheck`,
    `TournamentAdapter`
  - [x] Explicit order lifecycle with illegal-transition and overfill
    rejection
  - [x] FIFO portfolio ledger: cash, inventory, fees, realized /
    unrealized PnL, duplicate-fill protection, post-execution
    reconciliation
  - [x] Unit, invariants (Hypothesis) and regression test suites pass
  - [x] `make ruff` clean
- [x] **T1 — Exchange simulator** (done 2026-12-04)
  - [x] Limit order book with matching, queue position and fees
  - [x] Deterministic integer clock
  - [x] Implements `aegismm.core.protocols.Exchange`
  - [x] 8 scenarios: normal, bull, bear, high_volatility, crash, rally, thin_liquidity, toxic_informed_flow
  - [x] Deterministic replay, 139 unit tests pass, all invariants verified
- [ ] **T2 — First strategy**
  - [ ] Spread-capture market maker with inventory skew
  - [ ] Implements `aegismm.core.protocols.Strategy`
  - [ ] Emits only `Order` / `Cancel` decisions (no exchange access)
- [ ] **T3 — Risk engine**
  - [ ] Implements `aegismm.core.protocols.RiskCheck`
  - [ ] Max position, max order size, max open order count, max PnL
    drawdown gates
  - [ ] Every order passes through the risk layer before execution
- [ ] **T4 — Backtest harness**
  - [ ] Deterministic replay, PnL / drawdown / inventory reporting
  - [ ] `configs/` versioning, outputs to `results/` and `reports/`
- [ ] **T5 — Tournament adapter**
  - [ ] Only after the tournament protocol documentation is in hand
  - [ ] Implements the minimal `TournamentAdapter` protocol; fully
    independent of the exchange simulator

## Rules (all milestones)

1. Strategy never accesses exchange internals.
2. Risk validation sits between strategy and execution.
3. Exchange simulator and tournament adapter stay independent.
4. No speculative tournament protocol.
5. No fabricated performance claims.
