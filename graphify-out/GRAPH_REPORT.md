# Graph Report - AegisMM  (2026-12-05)

## Corpus Check
- Corpus is ~41,797 words - fits in a single context window. You may not need a graph.

## Summary
- 769 nodes · 2193 edges · 41 communities (20 shown, 21 thin omitted)
- Extraction: 72% EXTRACTED · 28% INFERRED · 0% AMBIGUOUS · INFERRED: 621 edges (avg confidence: 0.92)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- FIFO Ledger & P&L Accounting
- Design Decisions & AI Log
- Risk Engine & Mandate Checks
- Order Book Matching
- Order Lifecycle & Transitions
- Fee Schedules & Quote Types
- Event Log & Replay
- Core Package & Protocols
- Exchange Invariant Property Tests
- Strategy Protocol & Fixed Baseline
- Exchange Engine Core
- Adaptive Config & Strategy Tests
- Adaptive Strategy Quoting
- Market Simulator & Scenarios
- Exchange Engine Unit Tests
- Golden Fixture Generation
- Backtest Runner & Config
- Exchange Protocol & Book Snapshot
- Engine Performance Benchmark
- Tournament Adapter Protocol
- Frozen Type Validators
- Backtest & Fees Module Wiring
- Lifecycle State Machine Tests
- Strategy Comparison Tests
- Backtest Metrics Summary
- Fee Config Validation
- Demo Runner Script
- Experiment Runner Script
- Replay & Participant Tests
- AegisMM Package

## God Nodes (most connected - your core abstractions)
1. `Side` - 98 edges
2. `Order` - 71 edges
3. `FIFOLedger` - 63 edges
4. `ExchangeEngine` - 57 edges
5. `RiskConfig` - 45 edges
6. `RiskEngine` - 45 edges
7. `OrderState` - 44 edges
8. `BookSnapshot` - 36 edges
9. `OrderType` - 35 edges
10. `Fill` - 35 edges

## Surprising Connections (you probably didn't know these)
- `test_defaults_are_taker_pay()` --uses--> `FeeConfig`  [INFERRED]
  tests/unit/test_exchange_fees.py → src/aegismm/exchange/fees.py
- `test_fixed_config_defaults()` --uses--> `FixedConfig`  [INFERRED]
  tests/unit/test_strategies.py → src/aegismm/strategies/baseline.py
- `_build()` --uses--> `ExchangeEngine`  [INFERRED]
  benchmarks/bench_engine.py → src/aegismm/exchange/engine.py
- `_build()` --uses--> `FeeConfig`  [INFERRED]
  benchmarks/bench_engine.py → src/aegismm/exchange/fees.py
- `_seed_depth()` --uses--> `Order`  [INFERRED]
  benchmarks/bench_engine.py → src/aegismm/core/types.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Market Data -> Strategy -> Risk -> Exchange -> Ledger -> P&L Pipeline** — readme_fixedspreadstrategy, readme_riskengine, readme_exchangeengine, readme_fifoledger [EXTRACTED 1.00]
- **Crash 75% Loss Reduction Finding Corroborated Across Docs** — readme_crash_loss_reduction, submission_crash_loss_reduction, docs_submission_report_crash_analysis, docs_experiments_crash_finding [INFERRED 0.95]
- **Tournament Protocol Not Provided / No Spec Invention Design Stance** — docs_protocol_status_tournamentadapter, ai_log_tournamentadapter_minimal, tracker_no_speculative_protocol_rule, docs_known_limitations_tournament_protocol [INFERRED 0.90]

## Communities (41 total, 21 thin omitted)

### Community 0 - "FIFO Ledger & P&L Accounting"
Cohesion: 0.07
Nodes (35): FIFOLedger, LedgerError, Lot, Position, PositionBook, Side, test_fifo_lot_quantities_always_positive_after_reconcile(), test_frozen_fill_survives_copy() (+27 more)

### Community 1 - "Design Decisions & AI Log"
Cohesion: 0.05
Nodes (48): AI Log: Append-only Decision Record, Duplicate-Fill Protection via seen_fill_ids, Order Lifecycle State Machine (NEW/ACTIVE/PARTIAL/FILLED/CANCELED/REJECTED), Technical Architecture Document, Cash/Position Conservation Invariants, Inventory Skew Quoting, Self-Trade Prevention (STP), Toxicity Awareness (Adverse Fill Scaling) (+40 more)

### Community 2 - "Risk Engine & Mandate Checks"
Cohesion: 0.10
Nodes (39): RiskConfig, RiskEngine, _market(), _order(), test_risk_config_accepts_latched_kill_switch(), test_risk_config_accepts_positive_limits(), test_risk_config_defaults(), test_risk_config_rejects_invalid_kill_switch() (+31 more)

### Community 3 - "Order Book Matching"
Cohesion: 0.08
Nodes (13): OrderBook, RestingOrder, EngineError, _max_payable(), _limit(), test_best_price_and_levels_ordering(), test_cancel_removes_entry_and_empty_level(), test_complete_drops_fully_filled_entry() (+5 more)

### Community 4 - "Order Lifecycle & Transitions"
Cohesion: 0.11
Nodes (33): apply_fill(), IllegalTransitionError, is_legal(), OrderLifecycleError, OverfillError, transition(), _Transition, OrderState (+25 more)

### Community 5 - "Fee Schedules & Quote Types"
Cohesion: 0.09
Nodes (36): Level, Quote, compute_fee(), test_defaults_are_taker_pay(), test_fee_truncates_toward_zero_for_charges(), test_negative_notional_rejected(), test_negative_rate_is_rebate_with_same_magnitude_rule(), test_non_int_rate_rejected() (+28 more)

### Community 6 - "Event Log & Replay"
Cohesion: 0.11
Nodes (13): canonical_json(), EventLog, replay(), _sha256_hex(), state_hash(), _engine(), _order(), test_canonical_json_is_sorted_and_tight() (+5 more)

### Community 7 - "Core Package & Protocols"
Cohesion: 0.11
Nodes (5): RiskCheck, Fill, MarketState, RiskVerdict, RiskGate

### Community 8 - "Exchange Invariant Property Tests"
Cohesion: 0.11
Nodes (9): _book_not_crossed(), _cash_conserved(), _make_engine(), _net_position_zero(), test_invariants_hold_after_arbitrary_sweep(), test_resting_limit_cannot_cross_its_own_side(), test_simulator_hash_is_independent_of_python_hash_seed(), test_simulator_is_deterministic_within_process() (+1 more)

### Community 9 - "Strategy Protocol & Fixed Baseline"
Cohesion: 0.15
Nodes (10): Cancel, Order, FixedConfig, FixedSpreadStrategy, test_baseline_strategy_deterministic(), test_baseline_strategy_produces_cancel_rebalance(), test_baseline_strategy_produces_orders_at_mid(), test_baseline_strategy_respects_quote_size() (+2 more)

### Community 11 - "Adaptive Config & Strategy Tests"
Cohesion: 0.16
Nodes (16): AdaptiveConfig, market_state_from_book(), make_ask(), make_bid(), make_snapshot(), test_adaptive_config_defaults(), test_adaptive_strategy_checks_risk(), test_adaptive_strategy_computes_mid_correctly() (+8 more)

### Community 12 - "Adaptive Strategy Quoting"
Cohesion: 0.13
Nodes (3): AdaptiveStrategy, test_adaptive_strategy_applies_inventory_skew(), test_adaptive_strategy_handles_crossed_book()

### Community 13 - "Market Simulator & Scenarios"
Cohesion: 0.14
Nodes (6): ScenarioConfig, _scenarios(), _rate_fires(), run_scenario(), _seed_book(), SimulationResult

### Community 14 - "Exchange Engine Unit Tests"
Cohesion: 0.28
Nodes (19): _eng(), _market(), _order(), test_cancel_returns_false_when_not_resting(), test_clock_advances_per_event(), test_duplicate_client_order_id_rejected(), test_fok_fills_in_full_when_book_thick(), test_fok_rejects_when_book_too_thin() (+11 more)

### Community 15 - "Golden Fixture Generation"
Cohesion: 0.16
Nodes (7): get_scenario(), UnknownScenario, main(), _golden_path(), test_golden_files_cover_all_eight_scenarios(), test_golden_state_hash_is_a_sha256_hexdigest(), test_scenario_summary_matches_golden()

### Community 16 - "Backtest Runner & Config"
Cohesion: 0.23
Nodes (4): BacktestConfig, run_backtest(), TestMetricsValidity, TestRunBacktest

### Community 17 - "Exchange Protocol & Book Snapshot"
Cohesion: 0.14
Nodes (5): Exchange, BookSnapshot, _compute_market_state(), test_compute_market_state_detects_crossed_book(), test_compute_market_state_handles_empty_book()

### Community 18 - "Engine Performance Benchmark"
Cohesion: 0.23
Nodes (6): _build(), main(), _run_ticks(), _seed_depth(), OrderType, TimeInForce

### Community 20 - "Frozen Type Validators"
Cohesion: 0.32
Nodes (4): _require_int(), _require_nonneg_int(), _require_pos_int(), _require_str()

### Community 23 - "Strategy Comparison Tests"
Cohesion: 0.33
Nodes (3): compare_strategies(), list_scenarios(), TestCompareStrategies

## Knowledge Gaps
- **3 isolated node(s):** `aegismm`, `Pinned Dev Dependencies (pytest, hypothesis, ruff; no runtime deps)`, `RiskConfig (max_position/max_order_qty/max_gross_exposure/max_loss_limit/kill_switch)`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 242 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **21 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Side` connect `FIFO Ledger & P&L Accounting` to `Risk Engine & Mandate Checks`, `Order Book Matching`, `Order Lifecycle & Transitions`, `Fee Schedules & Quote Types`, `Event Log & Replay`, `Core Package & Protocols`, `Exchange Invariant Property Tests`, `Strategy Protocol & Fixed Baseline`, `Exchange Engine Core`, `Adaptive Config & Strategy Tests`, `Adaptive Strategy Quoting`, `Market Simulator & Scenarios`, `Exchange Engine Unit Tests`, `Backtest Runner & Config`, `Engine Performance Benchmark`, `Backtest & Fees Module Wiring`, `Lifecycle State Machine Tests`?**
  _High betweenness centrality (0.136) - this node is a cross-community bridge._
- **Are the 77 inferred relationships involving `Side` (e.g. with `_run_ticks()` and `_seed_depth()`) actually correct?**
  _`Side` has 77 INFERRED edges - model-reasoned connections that need verification._
- **What connects `aegismm`, `Pinned Dev Dependencies (pytest, hypothesis, ruff; no runtime deps)`, `RiskConfig (max_position/max_order_qty/max_gross_exposure/max_loss_limit/kill_switch)` to the rest of the system?**
  _3 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `FIFO Ledger & P&L Accounting` be split into smaller, more focused modules?**
  _Cohesion score 0.07376543209876543 - nodes in this community are weakly interconnected._
- **Why does `Order` connect `Strategy Protocol & Fixed Baseline` to `FIFO Ledger & P&L Accounting`, `Risk Engine & Mandate Checks`, `Order Book Matching`, `Order Lifecycle & Transitions`, `Fee Schedules & Quote Types`, `Event Log & Replay`, `Core Package & Protocols`, `Exchange Engine Core`, `Adaptive Config & Strategy Tests`, `Adaptive Strategy Quoting`, `Market Simulator & Scenarios`, `Exchange Engine Unit Tests`, `Backtest Runner & Config`, `Exchange Protocol & Book Snapshot`, `Engine Performance Benchmark`, `Tournament Adapter Protocol`, `Frozen Type Validators`, `Backtest & Fees Module Wiring`, `Lifecycle State Machine Tests`?**
  _High betweenness centrality (0.118) - this node is a cross-community bridge._
- **Are the 33 inferred relationships involving `Order` (e.g. with `_run_ticks()` and `_seed_depth()`) actually correct?**
  _`Order` has 33 INFERRED edges - model-reasoned connections that need verification._
- **Should `Design Decisions & AI Log` be split into smaller, more focused modules?**
  _Cohesion score 0.05285592497868713 - nodes in this community are weakly interconnected._