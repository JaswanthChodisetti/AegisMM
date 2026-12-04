"""Unit tests for the T1 deterministic exchange engine."""

import pytest

from aegismm.core.protocols import Exchange
from aegismm.core.types import Order, OrderState, OrderType, Side, TimeInForce
from aegismm.exchange.engine import EngineError, ExchangeEngine
from aegismm.exchange.fees import FeeConfig


def _eng(**kw):
    return ExchangeEngine(symbol="S", **kw)


def _order(oid, strategy, side, price, qty, **kw):
    return Order(
        oid,
        strategy,
        "S",
        side,
        OrderType.LIMIT,
        price,
        qty,
        0,
        **kw,
    )


def _market(oid, strategy, side, qty, **kw):
    return Order(
        oid,
        strategy,
        "S",
        side,
        OrderType.MARKET,
        None,
        qty,
        0,
        **kw,
    )


def test_implements_exchange_protocol():
    assert isinstance(_eng(), Exchange)


def test_register_participant_twice_raises():
    eng = _eng()
    eng.register_participant("a", 100)
    with pytest.raises(EngineError):
        eng.register_participant("a", 100)


def test_resting_order_does_not_cross():
    eng = _eng()
    eng.register_participant("a", 0)
    eng.submit_order(_order("1", "a", Side.SELL, 105, 1))
    eng.submit_order(_order("2", "a", Side.BUY, 100, 1))
    snap = eng.book_snapshot("S")
    assert [level.price_ticks for level in snap.bids] == [100]
    assert [level.price_ticks for level in snap.asks] == [105]


def test_market_order_fills_best_levels_fifo():
    eng = _eng()
    eng.register_participant("m", 0)
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("m1", "m", Side.SELL, 100, 2))
    eng.submit_order(_order("m2", "m", Side.SELL, 101, 1))
    eng.submit_order(_market("t1", "t", Side.BUY, 3))
    assert eng.orders["t1"].state is OrderState.FILLED
    # one fill record per (maker level consumed), taker-side only
    prices = [f.price_ticks for f in eng.fills]
    assert prices == [100, 101]
    assert [f.quantity for f in eng.fills] == [2, 1]


def test_partial_remainder_of_market_order_cancels():
    eng = _eng()
    eng.register_participant("m", 0)
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("m1", "m", Side.SELL, 100, 2))
    eng.submit_order(_market("t1", "t", Side.BUY, 5))
    assert eng.orders["t1"].state is OrderState.CANCELED
    assert eng.orders["t1"].filled_quantity == 2


def test_market_orders_never_rest():
    eng = _eng()
    eng.register_participant("t", 10**9)
    eng.submit_order(_market("t1", "t", Side.BUY, 1))
    # no opposite liquidity at all: nothing matched, remainder cancelled
    assert eng.orders["t1"].state is OrderState.CANCELED
    assert eng.book_snapshot("S").bids == ()


def test_fok_rejects_when_book_too_thin():
    eng = _eng()
    eng.register_participant("m", 0)
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("m1", "m", Side.SELL, 100, 1))
    eng.submit_order(_market("t1", "t", Side.BUY, 2, time_in_force=TimeInForce.FOK))
    assert eng.orders["t1"].state is OrderState.REJECTED
    assert eng.fills == ()


def test_fok_fills_in_full_when_book_thick():
    eng = _eng()
    eng.register_participant("m", 0)
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("m1", "m", Side.SELL, 100, 3))
    eng.submit_order(_market("t1", "t", Side.BUY, 3, time_in_force=TimeInForce.FOK))
    assert eng.orders["t1"].state is OrderState.FILLED


def test_stp_cancels_own_order_and_continues_sweep():
    eng = _eng()
    eng.register_participant("a", 0)
    eng.submit_order(_order("own", "a", Side.SELL, 100, 1))
    eng.submit_order(_order("back", "a", Side.SELL, 101, 1))
    # a crossing market buy from the same participant
    eng.submit_order(_market("agg", "a", Side.BUY, 10))
    assert eng.orders["own"].state is OrderState.CANCELED
    assert eng.orders["back"].state is OrderState.CANCELED
    # the aggressor itself fills against nobody (all liquidity was its own)
    assert eng.orders["agg"].state is OrderState.CANCELED
    assert eng.fills == ()


def test_taker_fee_charged_taker_not_maker_by_default():
    eng = _eng(fees=FeeConfig(maker_rate_bps=0, taker_rate_bps=100))  # 1%
    eng.register_participant("m", 0)
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("m1", "m", Side.SELL, 1000, 10))
    eng.submit_order(_market("t1", "t", Side.BUY, 10))
    # one taker-side fill record per maker level consumed
    (taker_fill,) = eng.fills
    # notional = 1000*10 = 10000, 100 bps = 1% -> 100; maker rate 0
    assert taker_fill.fee == 100
    assert eng.fees_collected == 100
    assert eng.rebates_owed("m") == 0


def test_rebate_accrued_as_liability_not_fill_fee():
    eng = _eng(fees=FeeConfig(maker_rate_bps=-100, taker_rate_bps=100))
    eng.register_participant("m", 10**9)
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("m1", "m", Side.SELL, 1000, 10))
    eng.submit_order(_market("t1", "t", Side.BUY, 10))
    # negative maker fee must NOT leak into Fill.fee (validated >= 0)
    assert all(f.fee >= 0 for f in eng.fills)
    assert eng.rebates_owed("m") == 100  # notional 10000 * 1%
    assert eng.fees_collected == 100  # taker side only


def test_maker_cash_insufficient_cancels_resting_buy():
    eng = _eng(fees=FeeConfig())  # zero fees
    eng.register_participant("m", 100)  # cannot afford 990 * 1
    eng.register_participant("t", 10**9)
    eng.submit_order(_order("mbuy", "m", Side.BUY, 990, 1))
    # same-sell ask from m: SELLs are never cash-constrained
    eng.submit_order(_order("msell", "m", Side.SELL, 1000, 1))
    # taker market SELL sweeps the BID side; m cannot pay -> mbuy cancelled
    eng.submit_order(_market("t1", "t", Side.SELL, 1))
    assert eng.orders["mbuy"].state is OrderState.CANCELED
    assert eng.orders["msell"].state is OrderState.ACTIVE  # still resting
    assert eng.orders["t1"].state is OrderState.CANCELED  # no remaining liquidity


def test_market_buy_cash_bounded_fills_affordable_chunk():
    eng = _eng(fees=FeeConfig())  # zero fees
    eng.register_participant("m", 0)
    eng.register_participant("t", 1500)  # can afford 1.5 x 1000
    eng.submit_order(_order("m1", "m", Side.SELL, 1000, 2))
    eng.submit_order(_market("t1", "t", Side.BUY, 5))
    assert eng.orders["t1"].filled_quantity == 1
    # GTC remainder? MARKET orders never rest -> remainder cancelled
    assert eng.orders["t1"].state is OrderState.CANCELED


def test_duplicate_client_order_id_rejected():
    eng = _eng()
    eng.register_participant("a", 0)
    eng.submit_order(_order("dup", "a", Side.SELL, 100, 1))  # rests
    eng.submit_order(_order("dup", "a", Side.SELL, 100, 1))  # rejected duplicate
    assert eng.orders["dup"].state is OrderState.REJECTED
    assert eng.log.events[-1]["event"] == "rejected"


def test_cancel_returns_false_when_not_resting():
    eng = _eng()
    eng.register_participant("a", 0)
    assert eng.cancel("never-heard-of") is False


def test_clock_advances_per_event():
    eng = _eng()
    eng.register_participant("a", 0)
    assert eng.clock == 0
    eng.submit_order(_order("1", "a", Side.SELL, 100, 1))
    eng.cancel("1")
    assert eng.clock == 2
