"""Regression tests that lock the documented T0 behaviour.

These are the behaviour contract for the exchange simulator,
strategies, risk and backtest milestones: if a later change breaks
any of these, the change is a bug in that milestone, not in T0.
"""

from aegismm.core.ledger import FIFOLedger
from aegismm.core.lifecycle import LEGAL_TRANSITIONS, apply_fill, transition
from aegismm.core.types import Fill, Order, OrderState, OrderType, Side


def test_documented_lifecycle_table_is_frozen():
    """The transition table itself is part of the T0 contract."""
    assert LEGAL_TRANSITIONS[OrderState.NEW] == frozenset(
        {OrderState.ACTIVE, OrderState.REJECTED}
    )
    assert LEGAL_TRANSITIONS[OrderState.ACTIVE] == frozenset(
        {OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED}
    )
    assert LEGAL_TRANSITIONS[OrderState.PARTIAL] == frozenset(
        {OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED}
    )
    assert LEGAL_TRANSITIONS[OrderState.FILLED] == frozenset()
    assert LEGAL_TRANSITIONS[OrderState.CANCELED] == frozenset()
    assert LEGAL_TRANSITIONS[OrderState.REJECTED] == frozenset()


def test_full_order_journey_new_to_filled():
    order = Order(
        client_order_id="o1",
        strategy_id="s1",
        symbol="BTC",
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        price_ticks=100_000,
        quantity=3,
        created_at=0,
    )
    assert order.state is OrderState.NEW
    active = transition(order, OrderState.ACTIVE)
    partial = apply_fill(active, 1)
    assert partial.state is OrderState.PARTIAL and partial.filled_quantity == 1
    filled = apply_fill(partial, 2)
    assert filled.state is OrderState.FILLED and filled.filled_quantity == 3


def test_fifo_accounting_contract_round_trip():
    """Buy 10 @ 100 fee 2, sell 10 @ 110 fee 2 -> realized 100, fees 4,
    cash change = +100 - 4 = +96 on a zero start (proceeds cover it)."""
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(Fill("f1", "o", "BTC", Side.BUY, 100, 10, 2, 0))
    led.apply_fill(Fill("f2", "o", "BTC", Side.SELL, 110, 10, 2, 1))
    assert led.realized_pnl == 100
    assert led.total_fees == 4
    assert led.cash == 10_000 - 1002 + 1100 - 2


def test_fifo_accounting_contract_short_round_trip():
    """Short 5 @ 200, buy back 5 @ 180 -> realized 100."""
    led = FIFOLedger(starting_cash_ticks=0)
    led.apply_fill(Fill("f1", "o", "ETH", Side.SELL, 200, 5, 0, 0))
    led.apply_fill(Fill("f2", "o", "ETH", Side.BUY, 180, 5, 0, 1))
    assert led.realized_pnl == 100
    assert led.position("ETH").is_flat


def test_duplicate_fill_contract():
    led = FIFOLedger(starting_cash_ticks=10_000)
    fill = Fill("f1", "o", "X", Side.BUY, 10, 1, 0, 0)
    led.apply_fill(fill)
    try:
        led.apply_fill(fill)
        raise AssertionError("duplicate fill was accepted")
    except Exception as exc:
        assert type(exc).__name__ == "LedgerError"
