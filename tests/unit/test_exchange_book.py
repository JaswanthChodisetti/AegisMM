"""Unit tests for the T1 limit-order-book structure."""

import pytest

from aegismm.core.types import Order, OrderState, OrderType, Side
from aegismm.exchange.book import OrderBook


def _limit(oid, side, price, qty=1, state=OrderState.ACTIVE):
    return Order(
        client_order_id=oid,
        strategy_id="s",
        symbol="S",
        side=side,
        order_type=OrderType.LIMIT,
        price_ticks=price,
        quantity=qty,
        created_at=0,
        state=state,
    )


def test_rest_requires_limit_price():
    book = OrderBook("S")
    market = Order(
        "o", "s", "S", Side.BUY, OrderType.MARKET, None, 1, 0, state=OrderState.ACTIVE
    )
    with pytest.raises(ValueError):
        book.rest(market)


def test_price_time_priority_within_level():
    book = OrderBook("S")
    book.rest(_limit("a", Side.BUY, 100))
    book.rest(_limit("b", Side.BUY, 100))
    book.rest(_limit("c", Side.BUY, 101))
    # best level first, FIFO within it
    queue = [r.order.client_order_id for r in book.level(Side.BUY, None)]
    assert queue == ["c", "a", "b"]


def test_best_price_and_levels_ordering():
    book = OrderBook("S")
    for px in (98, 100, 99):
        book.rest(_limit(f"b{px}", Side.BUY, px))
    for px in (102, 101, 104):
        book.rest(_limit(f"a{px}", Side.SELL, px))
    assert book.best_price(Side.BUY) == 100
    assert book.best_price(Side.SELL) == 101
    bids = book.bid_levels()
    asks = book.ask_levels()
    assert [p for p, _ in bids] == [100, 99, 98]
    assert [p for p, _ in asks] == [101, 102, 104]
    assert book.bid_levels()[0] == (100, 1)


def test_empty_book_best_price_is_none():
    book = OrderBook("S")
    assert book.best_price(Side.BUY) is None
    assert book.best_price(Side.SELL) is None


def test_cancel_removes_entry_and_empty_level():
    book = OrderBook("S")
    book.rest(_limit("a", Side.BUY, 100))
    assert book.cancel("a") is True
    assert book.cancel("a") is False  # already gone
    assert book.bid_levels() == []


def test_complete_drops_fully_filled_entry():
    from aegismm.core.lifecycle import apply_fill

    book = OrderBook("S")
    entry = book.rest(_limit("a", Side.BUY, 100, qty=1))
    # simulate what the engine does: advance the entry's order to FILLED
    entry.order = apply_fill(entry.order, 1)
    book.complete("a")
    assert book.level(Side.BUY, 100) == []


def test_partial_fill_keeps_queue_position():
    book = OrderBook("S")
    first = book.rest(_limit("a", Side.BUY, 100, qty=2))
    book.rest(_limit("b", Side.BUY, 100, qty=1))
    from aegismm.core.lifecycle import apply_fill

    first.order = apply_fill(first.order, 1)
    assert [r.client_order_id for r in book.level(Side.BUY, 100)] == ["a", "b"]
    assert book.bid_levels() == [(100, 2)]  # a: 1 remaining, b: 1


def test_symbol_validation():
    with pytest.raises(ValueError):
        OrderBook("")
    with pytest.raises(ValueError):
        OrderBook(123)  # type: ignore[arg-type]
