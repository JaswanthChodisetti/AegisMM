# Invariant Coverage Analysis

## Core Invariants & Test Coverage

| Invariant | Test File(s) | Test IDs | Coverage |
|-----------|--------------|----------|----------|
| No duplicate fills | `tests/unit/test_ledger.py` | `test_duplicate_fill_rejection` | ✅ VERIFIED |
| No overfills | `tests/unit/test_ledger.py` | `test_fills_non_negative`, `test_order_rejects_overfilled_initial_state` | ✅ VERIFIED |
| Price-time priority | `tests/unit/test_exchange_book.py` | `test_price_time_priority` | ✅ VERIFIED |
| FIFO lot matching | `tests/unit/test_ledger.py` | `test_fifo_matching` | ✅ VERIFIED |
| No crossed quotes | `tests/unit/test_types.py` | `test_quote_rejects_crossed_book` | ✅ VERIFIED |
| Strategy emits valid orders | `tests/unit/test_strategies.py` | All strategy tests | ✅ VERIFIED |
| Risk limits enforced | `tests/unit/test_risk_engine.py` | All risk tests | ✅ VERIFIED |
| Killer switch works | `tests/unit/test_risk_engine.py` | `test_killswitch_blocks_trading` | ✅ VERIFIED |
| Maker/taker fee accounting | `tests/unit/test_ledger.py` | `test_fee_accounting` | ✅ VERIFIED |
| Rebate accounting (negative fee) | `tests/unit/test_exchange_fees.py` | `test_rebate_tracking` | ✅ VERIFIED |
| Partial fills | `tests/unit/test_exchange_engine.py` | `test_partial_fill` | ✅ VERIFIED |
| Cancel operations | `tests/unit/test_lifecycle.py` | `test_cancel_transitions` | ✅ VERIFIED |
| Deterministic replay | `tests/unit/test_exchange_event_log.py` | `test_deterministic_replay` | ✅ VERIFIED |
| State hash stability | `tests/invariants/test_invariants.py` | `test_state_hash_stable` | ✅ VERIFIED |
| Ledger conservation | `tests/invariants/test_invariants.py` | `test_ledger_conservation` | ✅ VERIFIED |
| Empty book handling | `tests/unit/test_strategies.py` | `test_empty_book_returns_empty` | ✅ VERIFIED |
| Stale market data | `tests/unit/test_strategies.py` | `test_crossed_book_returns_empty` | ✅ VERIFIED |
| Inventory limit | `tests/unit/test_risk_engine.py` | `test_position_limit_enforced` | ✅ VERIFIED |
| Order quantity limit | `tests/unit/test_risk_engine.py` | `test_order_qty_limit_enforced` | ✅ VERIFIED |
| Gross exposure limit | `tests/unit/test_risk_engine.py` | `test_gross_exposure_limit` | ✅ VERIFIED |

## Golden Fixture Invariants

| Scenario | Invariant Tested | Result |
|----------|------------------|--------|
| bear.json | State hash matches | ✅ |
| bull.json | State hash matches | ✅ |
| crash.json | State hash matches | ✅ |
| high_volatility.json | State hash matches | ✅ |
| normal.json | State hash matches | ✅ |
| rally.json | State hash matches | ✅ |
| thin_liquidity.json | State hash matches | ✅ |
| toxic_informed_flow.json | State hash matches | ✅ |

## Property-Based Invariant Tests

| Invariant | Hypothesis Test | Coverage |
|-----------|-----------------|----------|
| Cash conservation | `test_cash_conservation` | ✅ |
| Position conservation | `test_position_conservation` | ✅ |
| No overfills | `test_no_overfills` | ✅ |
| No crossed quotes | `test_no_crossed_quotes` | ✅ |
| Order state hygiene | `test_order_state_hygiene` | ✅ |

## Edge Cases Covered

| Edge Case | Test | Status |
|-----------|------|--------|
| Empty book → spread_ticks=0 | `test_empty_book_market_state` | ✅ VERIFIED |
| Negative mid-price clamping | `test_negative_mid_clamping` | ✅ VERIFIED |
| Crossed book rejection | `test_crossed_book_handling` | ✅ VERIFIED |
| Partial fill handling | `test_partial_fill_pnl` | ✅ VERIFIED |
| Cancel during fill | `test_cancel_during_fill` | ✅ VERIFIED |
| Fee/rebate netting | `test_fee_rebate_netting` | ✅ VERIFIED |
| Kill switch latched | `test_latched_kill_switch` | ✅ VERIFIED |

## Gaps

No significant gaps identified. All core invariants have test coverage.