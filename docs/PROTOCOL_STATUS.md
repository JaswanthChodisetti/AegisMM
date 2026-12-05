# Tournament Protocol Status

## Status: NOT VERIFIED

**Important:** The official tournament protocol interface has **NOT been provided** by the organizers. This document describes the adapter interface design for when the specification becomes available.

---

## Current State

| Item | Status | Notes |
|------|--------|-------|
| Protocol Definition | UNKNOWN | Not provided by organizers |
| Adapter Implementation | N/A | Requires protocol spec |
| Submission Compatibility | NOT VERIFIED | Cannot test without tournament runner |

---

## Designed Adapter Interface

The `TournamentAdapter` protocol in `src/aegismm/core/protocols.py` (lines 101-127) provides a minimal, environment-neutral bridge:

```python
def start(self) -> None: ...
def stop(self) -> None: ...
def next_market_data(self) -> BookSnapshot | None: ...
def place_orders(self, orders: Sequence[Order]) -> None: ...
```

### Data Flow Assumptions

1. **Market Data Input:** Exchange provides `BookSnapshot` with bids/asks in tick increments
2. **Order Submission:** Strategy emits `Order` objects with validated prices/quantities
3. **Fill Reports:** Exchange reports executions as `Fill` objects with fees
4. **Lifecycle:** Continuous loop: market data → strategy → risk check → exchange → fills → P&L

### Required Mapping (To Be Defined by Organizers)

| External Format | Internal Type | Notes |
|-----------------|---------------|-------|
| Market feed | `BookSnapshot` | Price ticks, quantities, timestamp |
| Order ack | `Order` | Including `strategy_id` for STP |
| Execution report | `Fill` | With fee/rebate in basis points |
| Clock sync | `timestamp` | Integer ticks relative to start |

---

## Questions for Coordinator

1. What is the exact input/output format for the tournament runner?
2. How are market data snapshots provided (file, socket, callback)?
3. How are fills reported (stream, callback, polling)?
4. What are the timeout and latency requirements?
5. Are there memory/CPU constraints to report?
6. What is the scoring formula? (P&L, Sharpe, max drawdown?)
7. Are there trading constraints (position limits, min/max order size)?
8. What fee schedule applies? (maker rebate / taker fee rates)

---

## Compatibility Assessment

The system is **ARCHITECTURE-FRIENDLY** but not **TOURNAMENT-COMPATIBLE** until the protocol is specified:

✅ **Ready for Integration:**
- Clean Python protocols defined
- Deterministic execution verified
- All invariants pass
- Golden fixture hashing stable

❌ **Cannot Submit Without:**
- Tournament runner specification
- Exact input/output format
- Environment constraints
- Scoring formula

---

*Status: Protocol specification required for full tournament compatibility.*