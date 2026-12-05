# Known Limitations & Future Extensions

This document enumerates the system's current boundaries, assumptions, and potential areas for future development.

---

## 1. Exchange & Matching Engine

| Limitation | Description | Mitigation / Note |
|:---|---|:---|
| No Crossed Book Prevention | The `market_state()` spread clamping uses `max(0, ask - bid)`. This does not actively prevent crossed books; it only sanitizes output. | Crossed books are prevented structurally in the matching engine via STP and maker-cash cancellation logic. |
| No Order Modification | Orders are either submitted or canceled; partial modifications are not supported. | Strategies must cancel and resubmit with new parameters. |
| FOK Rejection Race | FOK order rejection is evaluated by simulating a partial sweep without execution before order state transition. | Acceptable for deterministic testing; production engines may need better pre-check integration. |

---

## 2. Risk Engine

| Limitation | Description | Mitigation / Note |
|:---|---|:---|
| Loss Limit Not Enforced | `max_loss_limit` configuration exists but is not implemented (T2 placeholder). | Future work: simulate unrealized P&L impact before each order. |
| No Real-Time Price Check | Position limits use ledger-tracked position; does not re-compute from live market mid. | Deterministic backtesting assumes market data arrives from a known seed. |
| `RiskEngine` Ledger Created with Zero Cash | `FIFOLedger(starting_cash_ticks=0)` is used for risk simulation. Cash limits are only enforced by the exchange engine. | Risk simulation is positional; financial limits are post-trade. |

---

## 3. Market-Making Strategies

| Limitation | Description | Mitigation / Note |
|:---|---|:---|
| Fixed `quote_rate_bps` | `FixedConfig.cancel_rate_bps` is applied deterministically in backtest, not as a probabilistic event. | Future work: event-driven cancellation scheduling. |
| No Post-Only Enforcement | Strategies do not explicitly flag post-only behavior. All limit orders rest (maker) unless matched immediately. | T0 protocol does not expose post-only; implicit by design. |
| No Iceberg / Hidden Orders | Only fully-displayed limit orders are supported. | T0 specification does not include hidden quantities. |
| No Pegged Orders | Prices are calculated off mid and submitted as absolute ticks. | T0 specification does not include pegged order types. |

---

## 4. Adverse Selection Metrics

| Limitation | Description | Mitigation / Note |
|:---|---|:---|
| One-Tick Lookahead | Adverse fill detection uses `next_move` from the deterministic mid sequence. | Valid for backtesting; real-time execution would need forward-looking or statistical indicators. |
| No Market Taker ID | Cannot distinguish informed flow from uninformed; classification is stochastic based on `signal_quality_bps`. | T1 simulator provides synthetic informed flow; real venues need order-book footprint analysis. |

---

## 5. Backtesting Framework

| Limitation | Description | Mitigation / Note |
|:---|---|:---|
| Single Symbol | Backtest is focused on one symbol (`SIM-1`). | Multi-asset portfolio extension would require position aggregation across symbols. |
| No Latency Modeling | Order submission and cancellation are instantaneous within the tick. | T1 clock advances on events; latencies would require event scheduling. |
| Scenario Parameters Fixed | All 8 scenarios have static parameters defined in `scenarios.py`. | New scenarios can be added by extending the scenario catalog. |

---

## 6. Tournament Protocol

The official tournament protocol interface is **not defined** within this repository. The system is designed to accept an external adapter once the specification is provided.

**Design for Integration (No Spec Invention):**

* The core module `aegismm.core.protocols` defines the minimal `Exchange` protocol:
  ```python
  class Exchange(Protocol):
      def submit_order(self, order: Order) -> None: ...
      def cancel(self, client_order_id: str) -> bool: ...
      def book_snapshot(self, symbol: str) -> BookSnapshot: ...
      def market_state(self, symbol: str) -> MarketState: ...
  ```

* An adapter should implement:
  * `Order` construction from external signals.
  * `BookSnapshot` / `MarketState` creation from the venue's market data feed.
  * `Fill` processing when executions are reported externally.

* The adapter must map external identifiers to internal `strategy_id` consistently across order submissions and fill reports to maintain STP integrity.

---

## 7. Numerical Precision

| Type | Convention | Source |
|:----|:----|:----|
| Price | `int` ticks | `types.py:121` |
| Quantity | `int` base units | `types.py:122` |
| Timestamp | `int` deterministic clock | `types.py:123` |
| Fee | `int` basis points, floor division | `fees.py:compute_fee` |

The formula for fee computation:
```python
def compute_fee(notional: int, rate_bps: int) -> int:
    return notional * rate_bps // 10_000
```
Negative `rate_bps` indicates a rebate; rebates are tracked in `ExchangeEngine.rebates_owed()` but NOT passed to the ledger's cash balance (to preserve conservation).

---

## 8. Open Questions & Future Work

1. **Dynamic Fee Schedules:** Adapt spreads based on fee tier tiers or rebate levels.
2. **Multi-Asset Portfolio:** Cross-asset position limits and correlation-based sizing.
3. **Real-Time Latency:** Modeling network and exchange latency in simulations.
4. **Loss Limit Circuit Breaker:** Implement `max_loss_limit` in Risk Engine with real-time PnL simulation.