# AegisMM

Adversarial market-making agent for the Yubi Engineering Challenge,
Problem 3.

This repository builds, validates and backtests a strategy that posts
orders into a live exchange under adversarial (quote-stripping)
participants. The design goal is a robust, explainable maker: small
edges, fast risk gating, tight inventory control, and deterministic,
auditable accounting.

## Layout (src-based)

```
src/aegismm/
  core/       # Frozen value types, order lifecycle, FIFO ledger, protocols
  exchange/   # Exchange simulator (independent of the tournament adapter)
  strategy/   # Market-making strategies
  risk/       # Risk validation layer (sits between strategy and execution)
  portfolio/  # Portfolio construction and sizing
  backtest/   # Replay and evaluation harness
  adapters/   # Environment adapters (tournament bridge, no invented protocol)
tests/
  unit/       # Fast deterministic tests
  invariants/ # Property-based tests (Hypothesis)
  regression/ # Locked-down behavioural tests
configs/      # Versioned strategy/risk configurations
results/      # Generated backtest outputs (gitignored)
reports/       # Generated evaluation reports (gitignored)
```

## Core conventions

* **Integer ticks.** Prices cross module boundaries as integers in the
  exchange's tick size. No floating point in exchange-facing values.
* **Integer quantities.** Base-asset units; no lot-size fractions.
* **Deterministic timestamps.** Integer exchange-clock values; wall
  clock never enters exchange-facing data.
* **Frozen data structures.** Every core type is a frozen dataclass.
* **Order lifecycle.** `NEW -> ACTIVE -> PARTIAL -> FILLED |
  CANCELED | REJECTED`; illegal transitions and overfills are
  rejected (see `aegismm.core.lifecycle`).
* **FIFO ledger.** Cash, inventory, fee and PnL accounting with
  duplicate-fill protection and reconciliation after every execution
  (see `aegismm.core.ledger`).

## Architecture rules

1. Strategies never access exchange internals; they consume market
   data objects and emit order intents.
2. Risk validation sits between the strategy and execution. Every
   order passes through the risk layer before it may reach the
   exchange.
3. The exchange simulator and the tournament adapter are fully
   independent modules.
4. No speculative tournament protocol: the adapter is written only
   against the tournament's documented interface.
5. No fabricated performance claims anywhere in this repository.

## Getting started

```bash
make venv        # creates .venv
make install     # installs aegismm and pinned dev dependencies
make test        # runs the full test suite
make ruff        # formatting / static checks
```

## Status

Milestones are tracked in [TRACKER.md](TRACKER.md). T0 (project
foundation) is complete: the core types, lifecycle, ledger and
protocols are implemented and tested. Later milestones: T1 exchange
simulator, T2 first strategy, T3 risk engine, T4 backtest harness.
