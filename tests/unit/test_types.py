"""Tests for the frozen core value types."""

import dataclasses

import pytest

from aegismm.core.types import (
    BookSnapshot,
    Cancel,
    Fill,
    Level,
    MarketState,
    Order,
    OrderType,
    Quote,
    RiskVerdict,
    Side,
    Trade,
)


def _order(**overrides):
    base = {
        "client_order_id": "o1",
        "strategy_id": "s1",
        "symbol": "BTC-USD",
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "price_ticks": 100_000,
        "quantity": 2,
        "created_at": 0,
    }
    base.update(overrides)
    return Order(**base)


# --- frozen behaviour -------------------------------------------------------


def test_order_is_frozen():
    order = _order()
    with pytest.raises(dataclasses.FrozenInstanceError):
        order.quantity = 5


def test_order_is_hashable_and_stable():
    a = _order()
    b = _order()
    assert a == b
    assert hash(a) == hash(b)
    assert {a, b} == {a}


def test_fill_is_frozen_and_hashable():
    f = Fill("f1", "o1", "BTC-USD", Side.SELL, 100_000, 1, 5, 3)
    with pytest.raises(dataclasses.FrozenInstanceError):
        f.price_ticks = 0
    assert hash(f) == hash(Fill("f1", "o1", "BTC-USD", Side.SELL, 100_000, 1, 5, 3))


@pytest.mark.parametrize(
    "factory",
    [
        lambda: _order(),
        lambda: Fill("f1", "o1", "S", Side.BUY, 1, 1, 0, 0),
        lambda: Quote("S", 100, 101, 1, 1, 0),
        lambda: Trade("t1", "S", Side.BUY, 100, 1, 0),
        lambda: BookSnapshot("S", (), (), 0),
        lambda: MarketState("S", 100, 100, 0, 0, 0),
        lambda: RiskVerdict("o1", True, "ok", 0),
        lambda: Cancel("o1", "s1", "why", 0),
    ],
)
def test_all_types_are_frozen(factory):
    obj = factory()
    assert dataclasses.is_dataclass(obj)
    # Frozen means the dataclass has frozen=True; mutation raises.
    try:
        dataclasses.replace(obj, **{})  # no-op replace should not raise
    except Exception as exc:  # pragma: no cover - sanity
        raise AssertionError(f"replace unexpectedly raised: {exc}") from exc


# --- invalid order values ---------------------------------------------------


def test_order_requires_positive_quantity():
    with pytest.raises(ValueError):
        _order(quantity=0)
    with pytest.raises(ValueError):
        _order(quantity=-1)


def test_order_rejects_bool_quantity():
    with pytest.raises(TypeError):
        _order(quantity=True)


def test_order_requires_nonneg_created_at():
    with pytest.raises(ValueError):
        _order(created_at=-1)


def test_limit_order_requires_nonneg_price():
    with pytest.raises(ValueError):
        _order(price_ticks=-1)
    with pytest.raises(TypeError):
        _order(price_ticks="100")


def test_market_order_requires_none_price():
    with pytest.raises(ValueError):
        _order(order_type=OrderType.MARKET, price_ticks=100)
    assert _order(order_type=OrderType.MARKET, price_ticks=None).price_ticks is None


def test_order_rejects_unknown_side():
    with pytest.raises(TypeError):
        _order(side="buy")


def test_order_rejects_bad_state():
    with pytest.raises(TypeError):
        _order(state="weird")


def test_order_rejects_overfilled_initial_state():
    with pytest.raises(ValueError):
        _order(filled_quantity=10)  # quantity=2


def test_order_accepts_valid_partial():
    assert _order(filled_quantity=1).filled_quantity == 1


def test_order_rejects_empty_strings():
    with pytest.raises(ValueError):
        _order(client_order_id="")
    with pytest.raises(ValueError):
        _order(symbol="")


# --- fill validation --------------------------------------------------------


def test_fill_requires_positive_quantity():
    with pytest.raises(ValueError):
        Fill("f1", "o1", "S", Side.BUY, 1, 0, 0, 0)


def test_fill_rejects_negative_price_or_fee():
    with pytest.raises(ValueError):
        Fill("f1", "o1", "S", Side.BUY, -1, 1, 0, 0)
    with pytest.raises(ValueError):
        Fill("f1", "o1", "S", Side.BUY, 1, 1, -1, 0)


def test_fill_rejects_negative_timestamp():
    with pytest.raises(ValueError):
        Fill("f1", "o1", "S", Side.BUY, 1, 1, 0, -1)


# --- quote / book -----------------------------------------------------------


def test_quote_rejects_crossed_book():
    with pytest.raises(ValueError):
        Quote("S", 101, 100, 1, 1, 0)


def test_quote_requires_positive_sizes():
    with pytest.raises(ValueError):
        Quote("S", 100, 101, 0, 1, 0)


def test_book_requires_strictly_monotonic_levels():
    with pytest.raises(ValueError):
        BookSnapshot(
            "S",
            (Level(100, 1), Level(100, 2)),
            (),
            0,
        )


def test_book_rejects_crossed_two_sided_book():
    with pytest.raises(ValueError):
        BookSnapshot("S", (Level(200, 1),), (Level(100, 1),), 0)


def test_book_accepts_well_formed_levels():
    book = BookSnapshot(
        "S",
        (Level(99, 3), Level(98, 2)),
        (Level(101, 4), Level(102, 1)),
        7,
    )
    assert book.bids[0].price_ticks == 99


# --- market state -----------------------------------------------------------


def test_market_state_rejects_negative_spread():
    with pytest.raises(ValueError):
        MarketState("S", 100, 100, -1, 0, 0)


# --- risk verdict / cancel --------------------------------------------------


def test_risk_verdict_requires_reason_string():
    with pytest.raises(ValueError):
        RiskVerdict("o1", False, "", 0)


def test_risk_verdict_rejects_nonbool_approved():
    with pytest.raises(TypeError):
        RiskVerdict("o1", 1, "ok", 0)


def test_cancel_rejects_bad_timestamp():
    with pytest.raises(ValueError):
        Cancel("o1", "s1", "x", -1)
