# AegisMM Technical Architecture

This document describes the design principles, core components, data flow, and safety invariants of the AegisMM system.

---

## 1. System Overview & Philosophy

AegisMM is an automated, risk-managed market-making system built for high-frequency algorithmic trading. It is designed around three strict principles:

1. **Integer-Only Arithmetic:** Prices (ticks), quantities (base units), fees (quote ticks), and timestamps (clock ticks) are integers. Floating-point types are completely prohibited in core exchange and ledger pathways to eliminate rounding drift across platforms.
2. **Deterministic Execution:** Given identical inputs and seeds, the exchange simulator, risk engine, and strategy produce byte-identical execution logs and state hashes (`SHA-256`).
3. **Pre-Trade Risk Control:** No strategy order reaches the exchange without first passing through an explicit risk gate (`RiskEngine`).

---

## 2. Core Components

```
                   ┌──────────────────────────────────┐
                   │          BacktestRunner          │
                   └────────────────┬─────────────────┘
                                    │
                                    ▼
┌──────────────────┐      ┌──────────────────┐      ┌──────────────────┐
│  AdaptiveStrategy│ ───> │    RiskEngine    │ ───> │  ExchangeEngine  │
│    (T3 Engine)   │      │   (T2 Controls)  │      │   (T1 Simulator) │
└────────┬─────────┘      └────────┬─────────┘      └────────┬─────────┘
         │                         │                         │
         ▼                         ▼                         ▼
┌──────────────────┐      ┌──────────────────┐      ┌──────────────────┐
│  MarketState /   │      │   RiskVerdict    │      │    FIFOLedger    │
│  BookSnapshot    │      │  (Approve/Reject)│      │  (Lots / PnL)    │
└──────────────────┘      └──────────────────┘      └──────────────────┘
```

### 2.1 Core Types & Value Objects (`src/aegismm/core/`)
* `Order`: Frozen value object capturing `client_order_id`, `strategy_id`, `symbol`, `side`, `order_type`, `price_ticks`, `quantity`, `created_at`, `state`, `filled_quantity`, and `time_in_force`.
* `Fill`: Execution record capturing `fill_id`, `client_order_id`, `symbol`, `side`, `price_ticks`, `quantity`, `fee`, and `timestamp`.
* `MarketState`: Mid price, spread, last price, volume, and clock snapshot.
* `OrderState` & `lifecycle.py`: State machine governing valid transitions (`NEW` → `ACTIVE` → `PARTIAL` → `FILLED`/`CANCELED`/`REJECTED`).

### 2.2 FIFO Ledger (`src/aegismm/core/ledger.py`)
Tracks inventory, cash, realized P&L, and unrealized P&L using discrete lot matching:
* Long lots and short lots are maintained in deque structures.
* Opposing fills match against open lots on a FIFO basis.
* Realized P&L: $(P_{\text{close}} - P_{\text{open}}) \times Q$ for long lots, $(P_{\text{open}} - P_{\text{close}}) \times Q$ for short lots.
* Cash and position conservation identities are verified after every execution.

### 2.3 Exchange Engine (`src/aegismm/exchange/engine.py`)
A single-session, price-time priority limit order book:
* **Matching:** Walks opposite side levels in price-time order.
* **Self-Trade Prevention (STP):** Cancels resting orders belonging to the aggressor's `strategy_id` before matching.
* **Maker Cash Validation:** Cancels resting BUY orders if maker cash is insufficient to pay notional + fee.
* **Fee & Rebate Schedule:** Deducts maker/taker fees; accrues negative fees as exchange rebate liabilities (`rebates_owed`).
* **Event Log & State Hash:** Captures canonical JSON representations and state hashes at every step.

### 2.4 Risk Engine (`src/aegismm/risk/engine.py`)
Pre-trade risk validator implementing the `RiskCheck` protocol:
* Enforces `max_position`, `max_order_qty`, `max_gross_exposure`.
* Validates market state (rejects orders if spread is crossed / invalid).
* Supports latched kill switch (`KILLSWITCH_LATCHED`).
* Cancels are always permitted without risk gating.

### 2.5 Market-Making Strategies (`src/aegismm/strategies/`)
* **`FixedSpreadStrategy` (Baseline):** Posts symmetric quotes at `mid ± spread/2`.
* **`AdaptiveStrategy` (Advanced):**
  * **Inventory Skew:** Adjusts quote prices dynamically based on current inventory ($\text{skew} = \min(\text{max\_pos}, |\text{pos}| \times k)$). Shifts bids/asks down when long to encourage selling, up when short to encourage buying.
  * **Volatility-Adjusted Spread:** Calculates rolling realized volatility over a window and expands quote spreads during volatile market regimes.
  * **Toxicity Awareness:** Monitors adverse fills and scales down order sizes during toxic flow.

### 2.6 Backtesting Harness (`src/aegismm/backtest/runner.py`)
* Replays 8 market scenario profiles (`normal`, `bull`, `bear`, `high_volatility`, `crash`, `rally`, `thin_liquidity`, `toxic_informed_flow`).
* Evaluates performance metrics: Gross P&L, Net P&L (including fee rebates), Max Drawdown, Average/Max Inventory, Fills, Informed Fills, Adverse Fills, Average Spread, and Realized Volatility.

---

## 3. Data Flow

1. **Market Event Arrival:** Exchange clock advances; `MarketState` and `BookSnapshot` are derived.
2. **Strategy Evaluation:** Strategy receives `BookSnapshot`, calculates fair value (mid), updates volatility window, checks position, and emits desired `Order` or `Cancel` decisions.
3. **Risk Checking:** Orders pass into `RiskEngine.check()`. If approved, they proceed to exchange submission.
4. **Order Execution:** Exchange matches orders against resting LOB orders, produces `Fill` events, updates participant `FIFOLedger` instances, charges/accrues fees & rebates, and updates `MarketState`.
5. **Metric Logging:** `BacktestRunner` tracks inventory trajectory and mid price history for real-time drawdown and risk metric computation.

---

## 4. Invariants & Verification

The codebase maintains strict automated invariant checks (`tests/invariants/`):
1. **Cash Conservation:** $\sum \text{Cash} = \sum \text{Starting Cash} - \text{Fees Collected}$.
2. **Position Conservation:** $\sum \text{Net Position} = 0$ across all market participants.
3. **Order State Hygiene:** No illegal transitions; no overfilling; state transitions match lifecycle rules.
4. **Deterministic Hashes:** Equal seeds yield identical `state_hash()` values across test runs.
