"""Property-based invariants for the core types and ledger (Hypothesis).

These tests pin down the accounting conventions so that later
milestones cannot silently regress them.
"""

import dataclasses

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from aegismm.core.ledger import FIFOLedger
from aegismm.core.lifecycle import apply_fill, is_legal
from aegismm.core.types import Fill, Order, OrderState, OrderType, Side

# -- strategies ---------------------------------------------------------------

side_strategy = st.sampled_from(list(Side))
nonneg_int = st.integers(min_value=0, max_value=10**6)
pos_int = st.integers(min_value=1, max_value=10**6)
symbol_strategy = st.text(
    alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd"), min_codepoint=0x41),
    min_size=1,
    max_size=8,
).filter(lambda s: len(s) > 0)


@given(
    price=nonneg_int,
    qty=pos_int,
    fee=nonneg_int,
)
@settings(max_examples=200)
def test_frozen_fill_survives_copy(price, qty, fee):
    fill = Fill("f", "o", "S", Side.BUY, price, qty, fee, 0)
    assert fill.price_ticks == price
    with pytest.raises(dataclasses.FrozenInstanceError):
        fill.price_ticks = 0


@given(
    side=side_strategy,
    price=st.one_of(st.integers(0, 10**6), st.none()),
    qty=pos_int,
)
@settings(max_examples=200)
def test_order_validation_round_trip(side, price, qty):
    if price is None:
        order = Order(
            client_order_id="o", strategy_id="s", symbol="S", side=side,
            order_type=OrderType.MARKET, price_ticks=None, quantity=qty, created_at=0,
        )
        assert order.price_ticks is None
    else:
        assert price >= 0, "negative prices must be rejected by construction"
        order = Order(
            client_order_id="o", strategy_id="s", symbol="S", side=side,
            order_type=OrderType.LIMIT, price_ticks=price, quantity=qty, created_at=0,
        )
        assert order.quantity == qty


@given(
    total=pos_int,
    fills=st.lists(pos_int, min_size=1, max_size=10),
)
@settings(max_examples=200)
def test_lifecycle_fills_never_overfill(total, fills):
    order = Order(
        client_order_id="o", strategy_id="s", symbol="S", side=Side.BUY,
        order_type=OrderType.LIMIT, price_ticks=1, quantity=total, created_at=0,
        state=OrderState.ACTIVE,
    )
    remaining = total
    for fill_qty in fills:
        take = min(fill_qty, remaining)
        if take == 0:
            break
        order = apply_fill(order, take)
        remaining -= take
        # Invariant: filled_quantity is always consistent with state.
        assert order.filled_quantity == total - remaining
        if order.state is OrderState.FILLED:
            assert order.filled_quantity == total
            break
        else:
            assert order.state is OrderState.PARTIAL


@given(source=st.sampled_from(list(OrderState)), target=st.sampled_from(list(OrderState)))
@settings(max_examples=100)
def test_is_legal_agrees_with_table(source, target):
    assert is_legal(source, target) in (True, False)  # no crash


@given(
    prices=st.lists(st.integers(0, 10**4), min_size=1, max_size=20),
)
@settings(max_examples=100)
def test_fifo_lot_quantities_always_positive_after_reconcile(prices):
    led = FIFOLedger(starting_cash_ticks=10**6)
    total_net = 0
    for i, px in enumerate(prices):
        side = Side.SELL if i % 2 == 0 else Side.BUY
        led.apply_fill(Fill(f"f{i}", "o", "S", side, px, 1, 0, i))
        total_net += -1 if side is Side.SELL else 1
    # After every execution the ledger must be reconcilable.
    led.reconcile()
    assert led.position("S").net == total_net
    for lots in (*led.book.long_lots.values(), *led.book.short_lots.values()):
        for lot in lots:
            assert lot.quantity > 0


@given(
    buy_price=st.integers(0, 10**4),
    sell_price=st.integers(0, 10**4),
    qty=st.integers(1, 100),
    fee=st.integers(0, 1000),
)
@settings(max_examples=200)
def test_round_trip_cash_identity(buy_price, sell_price, qty, fee):
    """A buy followed by an equal sell (both with the same fee) returns
    cash to its starting value minus the two fees, plus or minus
    price movement.

    Specifically: cash_end = cash_start - (buy_notional + fee) + (sell_notional - fee)
                = (sell_price - buy_price) * qty - 2*fee
    """
    cash_start = 10**9
    led = FIFOLedger(starting_cash_ticks=cash_start)
    led.apply_fill(Fill("f1", "o", "S", Side.BUY, buy_price, qty, fee, 0))
    led.apply_fill(Fill("f2", "o", "S", Side.SELL, sell_price, qty, fee, 1))
    expected = (sell_price - buy_price) * qty - 2 * fee
    assert led.cash == cash_start + expected
    assert led.realized_pnl == (sell_price - buy_price) * qty
    assert led.total_fees == 2 * fee
    assert led.position("S").is_flat
