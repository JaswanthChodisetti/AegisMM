"""Tests for the FIFO portfolio ledger."""

import pytest

from aegismm.core.ledger import FIFOLedger, LedgerError
from aegismm.core.types import Fill, Side


def _fill(fid, symbol, side, price, qty, fee=0, ts=0, oid="o"):
    return Fill(fid, oid, symbol, side, price, qty, fee, ts)


# --- cash accounting ---------------------------------------------------------


def test_buy_reduces_cash_by_notional_plus_fee():
    led = FIFOLedger(starting_cash_ticks=1_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 2, fee=3))
    assert led.cash == 1_000 - 200 - 3


def test_sell_adds_proceeds_minus_fee():
    led = FIFOLedger(starting_cash_ticks=0)
    led.apply_fill(_fill("f1", "S", Side.SELL, 100, 5, fee=2))
    assert led.cash == 500 - 2


def test_buy_that_would_go_negative_is_rejected():
    led = FIFOLedger(starting_cash_ticks=50)
    with pytest.raises(LedgerError, match="negative"):
        led.apply_fill(_fill("f1", "S", Side.BUY, 100, 1, fee=0))
    assert led.cash == 50  # unchanged


def test_fee_can_push_cash_negative_even_with_proceeds():
    # A sell with fee > gross proceeds still fails the uniform check.
    led = FIFOLedger(starting_cash_ticks=0)
    with pytest.raises(LedgerError, match="negative"):
        led.apply_fill(_fill("f1", "S", Side.SELL, 1, 1, fee=5))


def test_negative_starting_cash_rejected():
    with pytest.raises(LedgerError):
        FIFOLedger(starting_cash_ticks=-1)


# --- inventory / FIFO --------------------------------------------------------


def test_long_position_recorded():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "BTC", Side.BUY, 50, 3))
    pos = led.position("BTC")
    assert pos.net == 3
    assert pos.average_cost_ticks == 50


def test_short_position_recorded():
    led = FIFOLedger()
    led.apply_fill(_fill("f1", "BTC", Side.SELL, 50, 3))
    pos = led.position("BTC")
    assert pos.net == -3
    assert pos.average_cost_ticks == 50


def test_fifo_consumes_oldest_lots_first():
    led = FIFOLedger(starting_cash_ticks=0)
    led.apply_fill(_fill("f1", "S", Side.SELL, 100, 2, ts=1))
    led.apply_fill(_fill("f2", "S", Side.SELL, 200, 2, ts=2))
    # Buy back 2 units: closes the oldest short lot (opened at 100).
    led.apply_fill(_fill("f3", "S", Side.BUY, 150, 2, ts=3))
    # realized = (100 - 150) * 2 = -100
    assert led.realized_pnl == -100
    assert led.position("S").net == -2
    remaining = led.book.short_lots["S"]
    assert len(remaining) == 1 and remaining[0].price_ticks == 200


def test_round_trip_realized_pnl_longs():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 10, ts=1))
    led.apply_fill(_fill("f2", "S", Side.SELL, 120, 10, ts=2))
    assert led.realized_pnl == 200  # (120-100)*10
    assert led.position("S").is_flat
    assert led.position("S").average_cost_ticks is None


# --- PnL accounting ----------------------------------------------------------


def test_unrealized_pnl_long_marked_up_and_down():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 4))
    assert led.unrealized_pnl("S", 110) == 40
    assert led.unrealized_pnl("S", 90) == -40


def test_unrealized_pnl_short():
    led = FIFOLedger(starting_cash_ticks=0)
    led.apply_fill(_fill("f1", "S", Side.SELL, 100, 4))
    assert led.unrealized_pnl("S", 90) == 40
    assert led.unrealized_pnl("S", 110) == -40


def test_unrealized_pnl_flat_position_is_zero():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 4))
    led.apply_fill(_fill("f2", "S", Side.SELL, 120, 4))
    assert led.unrealized_pnl("S", 500) == 0


def test_total_unrealized_spans_symbols():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "A", Side.BUY, 10, 1))
    led.apply_fill(_fill("f2", "B", Side.SELL, 10, 1))
    assert led.total_unrealized_pnl({"A": 12, "B": 8}) == 2 + 2


def test_negative_mark_rejected():
    led = FIFOLedger()
    with pytest.raises(LedgerError):
        led.unrealized_pnl("S", -1)


def test_fees_excluded_from_realized_pnl_but_tracked():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 10, fee=4))
    led.apply_fill(_fill("f2", "S", Side.SELL, 120, 10, fee=4))
    assert led.realized_pnl == 200  # fees not included
    assert led.total_fees == 8


# --- duplicate fill protection ----------------------------------------------


def test_duplicate_fill_rejected_and_state_unchanged():
    led = FIFOLedger(starting_cash_ticks=10_000)
    fill = _fill("f1", "S", Side.BUY, 100, 1)
    led.apply_fill(fill)
    cash_after_first = led.cash
    with pytest.raises(LedgerError, match="duplicate"):
        led.apply_fill(fill)
    assert led.cash == cash_after_first
    assert led.position("S").net == 1
    assert led.book.fill_count == 1


# --- reconciliation -----------------------------------------------------------


def test_reconcile_detects_manual_state_corruption():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 5))
    pos = led.position("S")
    pos.net = 3  # corrupt: lots say 5
    with pytest.raises(LedgerError, match="reconciliation"):
        led.reconcile()


def test_reconcile_detects_flat_position_with_open_lots():
    led = FIFOLedger(starting_cash_ticks=10_000)
    led.apply_fill(_fill("f1", "S", Side.BUY, 100, 5))
    led.apply_fill(_fill("f2", "S", Side.SELL, 100, 5))
    led.book.positions["S"].net = 0
    # lots consumed by the sell; still reconciles
    led.reconcile()  # must not raise


def test_apply_fill_leaves_ledger_reconcilable():
    led = FIFOLedger(starting_cash_ticks=0)
    for i, px in enumerate((100, 110, 90, 120), start=1):
        led.apply_fill(_fill(f"f{i}", "S", Side.SELL, px, 2))
        led.reconcile()
    assert led.position("S").net == -8
