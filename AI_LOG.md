# AI Log

Append-only record of decisions, assumptions and interface choices
made while building AegisMM. Entries are timestamped and reference the
milestone they belong to.

---

## T0 — Project foundation (2026-12-04)

### 2026-12-04 — Core value-type decisions

**Frozen, hashable dataclasses.** Every exchange-facing value
(`Order`, `Fill`, `Quote`, `Trade`, `Level`, `BookSnapshot`,
`MarketState`, `RiskVerdict`, `Cancel`) is a frozen dataclass.
Rationale: value objects shared across the strategy / risk / ledger
layers must not be mutated in place, and frozen types are hashable so
they can be used as dict keys and set members in later milestones.

**Integer ticks, integer quantities, deterministic timestamps.** No
floating point crosses a module boundary. Timestamps are integer
exchange-clock values, not wall-clock. Rationale: deterministic
replay and exact PnL accounting depend on it; rounding errors are
forbidden by the accounting conventions.

**`Order.price_ticks: int | None`.** LIMIT orders require a non-
negative integer price; MARKET orders require `None`. Enforced in
`__post_init__`. This keeps the type honest: a market order that
carries a price is a bug caught at construction time.

**Validation in `__post_init__`.** All types validate their fields
at construction (positive quantities, non-negative prices/fees/
timestamps, non-empty ids, uncrossed quotes, strictly monotonic book
levels). This makes every invalid value impossible to hold, not just
hard to hold.

**Added `Cancel` and `Level` to the T0 type set.** `Cancel` is the
natural companion to `Order` for strategy decisions (cancelling a
resting order needs only the client order id, strategy id, a reason
and a timestamp). `Level` makes `BookSnapshot` well-typed rather than
a tuple of loose pairs. Both are documented extensions, not
inventions.

### 2026-12-04 — Order lifecycle decisions

**States:** `NEW -> ACTIVE -> PARTIAL -> FILLED | CANCELED | REJECTED`.
The transition table is data (`LEGAL_TRANSITIONS`) so the rule is
inspPECTable and testable, and `is_legal` / `transition` /
`apply_fill` are pure functions returning new `Order` values.

**`NEW` can become `REJECTED`** (pre-trade risk rejection before
activation) but not `PARTIAL` / `FILLED` / `CANCELED`. **`ACTIVE` and
`PARTIAL`** accept fills, cancellations and late rejections.
**Terminal states** (`FILLED`, `CANCELED`, `REJECTED`) accept no
outgoing transition.

**Overfill rejection.** A fill quantity must be positive and must not
exceed the unfilled remainder; violation raises `OverfillError`.
Fills into a terminal or `NEW` order raise `IllegalTransitionError`.
`bool` is explicitly rejected as a fill quantity (it is an `int`
subclass).

### 2026-12-04 — FIFO ledger decisions

**FIFO lots for inventory.** Long positions are a FIFO lot queue; a
sell consumes the oldest lots first. Short positions mirror this: a
buyback consumes the oldest short lots first. PnL is FIFO-based, not
average-cost; `Position.average_cost_ticks` is informational only.

**Cash accounting.** Buy costs `qty * price + fee`; sell earns
`qty * price - fee`. The uniform "cash may not go negative after a
fill" check is applied to both sides for symmetry and simplicity (a
sell with a fee larger than gross proceeds is rejected, which is the
safe direction).

**Realized PnL excludes fees.** Fees are tracked in
`PositionBook.total_fees` and are never folded into
`realized_pnl_ticks`. This keeps "trading PnL" and "cost of trading"
separately attributable.

**Unrealized PnL is mark-to-value.** Longs: `(mark - open) * q`;
shorts: `(open - mark) * q`. The mark is supplied by the caller.

**Duplicate-fill protection.** Every `Fill` is accounted exactly once;
the ledger keeps `seen_fill_ids` and re-applying a fill with the same
`fill_id` raises `LedgerError` without mutating state.

**Reconciliation after every execution.** `apply_fill` ends by
calling `reconcile()`, which asserts: lot quantities are positive,
lots' implied net equals the recorded position net per symbol, and
flat positions hold no open lots. This is the ledger's self-check.

### 2026-12-04 — Protocol decisions

**`TournamentAdapter` is deliberately minimal.** It contains no
assumed external tournament protocol — only `start` / `stop` /
`next_market_data` / `place_orders`. A concrete adapter will be
written against the actual tournament documentation in T5; inventing
one now would be speculative and is explicitly ruled out by the T0
brief.

**Exchange and TournamentAdapter are independent modules.** The
exchange simulator (T1) implements `Exchange`; the tournament adapter
(T5) implements `TournamentAdapter`. Neither imports the other, and
both build on the same core value types.

**Strategy never touches the exchange.** `Strategy` receives
`BookSnapshot` / `Fill` and emits `Order` / `Cancel`. All its output
passes through a `RiskCheck` before reaching an `Exchange`.

### 2026-12-04 — Test strategy

- `tests/unit/` — fast deterministic tests of type validation,
  lifecycle transitions, and ledger accounting.
- `tests/invariants/` — Hypothesis property tests: frozen types
  survive copying, fills never overfill, FIFO lots stay positive,
  round-trip cash/PnL identities hold.
- `tests/regression/` — the documented behaviour contract for later
  milestones (frozen transition table, round-trip PnL identities,
  duplicate-fill rejection).

### 2026-12-04 — Dependencies

Pinned minimal set: `pytest==9.2.0`, `hypothesis==6.170.28`,
`ruff==0.17.6`. No runtime dependencies — the package is pure Python
standard library.

---

## T4 — Validation & Submission (2026-12-05)

### AI-assisted code initially used spread_ticks=-1 for an empty-book case

**Original Issue:** In `src/aegismm/strategies/adaptive.py`, the
`market_state_from_book()` function was proposed to return `spread_ticks=-1`
when the order book is empty (no bids or asks).

**Discovery:** Test suite revealed `MarketState.__post_init__` validation
(`_require_nonneg_int`) rejects negative spread values, causing `ValueError`:
`"spread_ticks must be a non-negative integer, got -1"`.

**Fix:** Changed to `spread_ticks=0` — a valid non-negative sentinel value
that passes validation and signals "no market condition".

**Verification:** All 211 tests pass; golden fixture hashes remain stable.
