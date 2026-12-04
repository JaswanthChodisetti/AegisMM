# T1 — Frozen Interface Digest & Implementation Notes

This document records the actual T0 interface signatures (frozen, binding) and
any gaps from the T1 spec that must be handled minimally/compliantly.
It is living documentation for the exchange simulator implementation.

## 1. Numeric Types

| Type | Convention | Source |
|------|------------|--------|
| Price | `int` ticks | `types.py:121`, `Level.price_ticks`, `Quote.bid_price_ticks`, etc. |
| Quantity | `int` base units | `types.py:122`, `Fill.quantity`, `Level.quantity` |
| Timestamp | `int` deterministic clock | `types.py:123`, all `Fill.timestamp`, `BookSnapshot.timestamp` |
| Fee | `int` fee units (quote ticks) | `types.py:165` |

**Gap: Time-in-Force (TIF).**

- T0 interface does **not** include a `TimeInForce` enum or TIF field on `Order`.
- **T1 Compliant handling:**
  - LIMIT orders rest until fully filled, canceled, or explicitly canceled (GTC semantics per T1 spec).
  - MARKET orders execute immediately against the book; any unfilled remainder is **cancelled** (TIF=IOC semantics enforced by design).
  - IOC is **not** a distinct type; it is implicit for market orders.
- **Decision:** Add `time_in_force: TimeInForce | None = None` to `Order` in a backward-compatible way. Default to `None` meaning `GTC` for limits, `IOC` for market. **This IS a T0 modification**; see below.

**Gap: Fee field on Order (for taker fee disclosure).**

- `Fill` carries `fee`; `Order` does not expose expected fee.
- **Decision:** The exchange simulator computes fees from configuration; orders are not pre-validated for fee amount.

## 2. Types — Signatures (exact, from T0)

### Order (types.py:107-152)

```python
@dataclass(frozen=True)
class Order:
    client_order_id: str      # strategy-requested, unique
    strategy_id: str          # for attribution, STP
    symbol: str               # e.g. "BTC-USD"
    side: Side                # BUY | SELL
    order_type: OrderType     # LIMIT | MARKET
    price_ticks: int | None   # LIMIT: required non-negative
                              # MARKET: must be None
    quantity: int             # strictly positive
    created_at: int           # deterministic clock tick
    state: OrderState = NEW   # mutable by copy only
    filled_quantity: int = 0  # mutable by copy only
```

### Fill (types.py:155-177)

```python
@dataclass(frozen=True)
class Fill:
    fill_id: str              # engine-generated
    client_order_id: str      # links to Order
    symbol: str
    side: Side                # aggressor side
    price_ticks: int          # resting order's price
    quantity: int             # strictly positive
    fee: int                  # non-negative, deducted from cash
    timestamp: int
```

### Cancel (types.py:324-342)

```python
@dataclass(frozen=True)
class Cancel:
    client_order_id: str
    strategy_id: str
    reason: str
    timestamp: int
```

## 3. OrderState Lifecycle (lifecycle.py:62-73)

```
Legally allowed transitions:

NEW      -> ACTIVE, REJECTED
ACTIVE   -> PARTIAL, FILLED, CANCELED, REJECTED
PARTIAL  -> PARTIAL, FILLED, CANCELED, REJECTED
FILLED   -> (none, terminal)
CANCELED -> (none, terminal)
REJECTED -> (none, terminal)
```

**Implementation invariant:** Never mutate `Order` fields; use `transition()` and `apply_fill()` from lifecycle module.

## 4. Exchange Protocol (protocols.py:60-82)

```python
@runtime_checkable
class Exchange(Protocol):
    def submit_order(self, order: Order) -> None: ...
    def cancel(self, client_order_id: str) -> bool: ...
    def book_snapshot(self, symbol: str) -> BookSnapshot: ...
    def market_state(self, symbol: str) -> MarketState: ...
```

**Implementation requirements:**
- `submit_order` must accept only `Order` with `state=NEW`; it transitions through `ACTIVE`/`PARTIAL`/`FILLED`/`CANCELED`/`REJECTED` via lifecycle functions, never by raising exceptions for normal flow violations.
- `cancel` returns `True` only if the order was resting (`ACTIVE` or `PARTIAL`); returns `False` otherwise (already `FILLED`, `CANCELED`, `REJECTED`, or never existed).
- `book_snapshot` returns a `BookSnapshot` with `bids` descending, `asks` ascending.
- `market_state` returns derived mid-price, spread, volume from the book.

## 5. Ledger API (ledger.py)

```python
class FIFOLedger:
    apply_fill(fill: Fill) -> None
    unrealized_pnl(symbol: str, mark_price_ticks: int) -> int
    total_unrealized_pnl(marks: dict[str, int]) -> int
    position(symbol: str) -> Position
    cash: int
    realized_pnl: int
    total_fees: int
    reconcile() -> None
```

The exchange simulator must invoke `ledger.apply_fill()` for every executed `Fill`.
Fees are passed through the `Fill.fee` field; the ledger does **not** compute fees.
Fee computation is the engine's responsibility (T1-specific).

## 6. FIFO Lot Accounting (ledger.py:19-38)

- Long lots: array of `{price_ticks, quantity, side, opened_at}` consumed FIFO by sell.
- Short lots: same structure, consumed FIFO by buy.
- When buy exceeds open short lots → leftover becomes a new **long** lot (short closes).
- When sell exceeds open long lots → leftover becomes a new **short** lot (long closes).
- Realized PnL: `(close - open) * qty` for long, `(open - close) * qty` for short.
- **No average-cost accounting; only informational `average_cost_ticks` on Position.**

## 7. TIF Gap Resolution

Per T1 spec, a `TimeInForce` enum is needed:

```python
class TimeInForce(StrEnum):
    GTC = "gtc"    # Good-Till-Canceled: limit orders rest
    IOC = "ioc"    # Immediate-or-Cancel: match aggressively or cancel
    FOK = "fok"    # Fill-or-Kill: reject if not full immediate
```

**Backward-compatibility:**
- Add optional `time_in_force: TimeInForce | None = None` to `Order`.
- If `None` on LIMIT → treat as `GTC`.
- If `None` on MARKET → treat as `IOC` (already implied; no change).
- If `FOK` is requested but book cannot fully execute immediately → order rejected (`state=REJECTED`).

**This is the MINIMAL compliant addition; it is backward compatible because existing code passes no `time_in_force` argument.**

## 8. Self-Trade Prevention (STP) Policy

Per T1 spec, a participant must **never** receive fills against their own resting order.

**Policy (implemented): cancel-maker.**
- When the aggressor's sweep reaches a resting order with the same
  `strategy_id` at a fillable price, the engine **cancels that blocking
  own order** (event reason `stp_self_trade`) and continues the sweep
  past it.
- Cancelling — rather than skipping or rejecting the aggressor — is
  required so the book can never end the event crossed: an aggressor
  with an unfilled GTC remainder would otherwise rest *through* its own
  still-resting level.
- Consequence: no order ever records a fill against itself; a
  participant's own orders may end `CANCELED` because a later
  aggressor from the same participant crossed them.

**Rejected alternatives:** reject the whole aggressor (loses legitimate
fills against other participants' liquidity behind the own level), and
skip-in-place (leaves a crossed book).

## 9. Deterministic ID Generation

- Fill IDs: taker side `f{seq}`, maker side `m{seq}`, and tape trades
  `t{seq}` where `seq` is the engine's monotonic fill sequence number
  (starts at 1 per engine instance; no UUID, no time, no random).
- The engine clock advances by exactly one integer tick per top-level
  event (`submit_order` / `cancel`); all fills of one event inherit that
  tick.
- All output is deterministic given identical input sequences,
  regardless of `PYTHONHASHSEED`. The event log is serialised with
  sorted keys and tight separators (see §10), and the state hash (§11)
  is taken over the canonical JSON of a normalised state view, so
  byte-identity holds across hash seeds and across processes.

## 10. Event Log Format (append-only, JSON)

Implemented event vocabulary (each event is a plain dict; the log holds
them in execution order and a per-step state hash):

```json
{"event": "order",    "order": {...}, "timestamp": 1}
{"event": "cancel",   "client_order_id": "...", "timestamp": 2}
{"event": "rested",   "client_order_id": "...", "filled_quantity": 0, "timestamp": 3}
{"event": "fill",     "fill": {...}, "maker_client_order_id": "...", "timestamp": 4}
{"event": "filled",   "client_order_id": "...", "timestamp": 5}
{"event": "cancelled_remainder", "client_order_id": "...", "reason": "ioc_remainder", "filled_quantity": n, "timestamp": 6}
{"event": "cancelled", "client_order_id": "...", "reason": "user_cancel|stp_self_trade|insufficient_maker_cash", "timestamp": 7}
{"event": "rejected", "client_order_id": "...", "reason": "order_state_not_new|duplicate_client_order_id|fok_not_fillable", "timestamp": 8}
```

Replay re-drives only `order` / `cancel` events into a fresh engine
(everything else is derived output). Enum-valued order fields are
round-tripped as their string values and re-hydrated on replay.

## 11. State Hash

After every log step, the engine hashes a **normalised state view** —
dict keys `clock`, `fill_seq`, `fees_collected`, `rebates`, `ledgers`
(cash / per-symbol net position / realized PnL / fees, participants
sorted by id), and `books` (aggregated bid/ask levels, last price,
volume, symbols sorted) — with:

```python
sha256(json.dumps(view, sort_keys=True, separators=(",", ":"),
                  ensure_ascii=True).encode())
```

`ExchangeEngine.state_hash()` is the single source of truth for
golden-file comparison and replay equality; the log records the running
hash at every step so a divergent replay is detected at the first
different tick.

## 12. Fee Rounding (T1 spec)

Per T1 requirements, fees are computed from notional (`price * qty`) at
integer **basis-point** rates, producing an integer fee.
`compute_fee(notional, rate_bps) = notional * rate_bps // 10_000`:
truncation toward zero for non-negative rates (floor for the charge
case). A **negative** rate is a rebate; the negative result is NOT
placed in `Fill.fee` (T0 `Fill` validates fee >= 0) — it is accrued to
the exchange as a **rebate liability** (`ExchangeEngine.rebates_owed`)
and excluded from the intra-session cash-conservation identity.

**Maker cash protection:** a resting BUY whose maker side cannot pay
notional + fee at execution time is cancelled (reason
`insufficient_maker_cash`) before the fill is attempted; a taker BUY
whose cash is insufficient fills only the affordable chunk (a
conservative floor bound), and its GTC remainder rests. SELLs are never
cash-constrained (proceeds >= fees for rates <= 100%). This also
guarantees no maker-impossible fill can leave the book crossed.

## 13. Unsupported Features in T0

| Feature | T0 Support | T1 Decision |
|---------|------------|-------------|
| Stop-limit orders | No | Not implemented; MARKET/LIMIT only |
| Post-only flag | No | Implied: resting limit = maker, market = taker |
| Iceberg hidden | No | No hidden orders |
| Pegged orders | No | No pegged orders |
| All-to-all matching | Protocol | `Exchange.submit_order` only accepts `Order`; `Fill` has single `client_order_id` per fill |

---

**Changes to T0 (backward-compatible):**

1. Add `TimeInForce` enum and optional `time_in_force` field to `Order`.
2. Update `Order.__post_init__` validation for the new field if present.
3. Nothing else: existing unit tests must still pass unchanged.