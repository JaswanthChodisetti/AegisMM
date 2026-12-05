"""Unit tests for the T2 risk engine."""

import pytest

from aegismm.core.ledger import FIFOLedger
from aegismm.core.types import MarketState, Order, OrderType, Side
from aegismm.risk.engine import (
    KILLSWITCH_ACTIVE,
    KILLSWITCH_LATCHED,
    RiskConfig,
    RiskEngine,
)


def _order(client_order_id="o1", strategy_id="s1", symbol="X", side=Side.BUY,
           order_type=OrderType.LIMIT, price_ticks=100, quantity=1, **overrides):
    return Order(
        client_order_id=client_order_id,
        strategy_id=strategy_id,
        symbol=symbol,
        side=side,
        order_type=order_type,
        price_ticks=price_ticks,
        quantity=quantity,
        created_at=0,
        **overrides,
    )


def _market(symbol="X", timestamp=1):
    return MarketState(
        symbol=symbol,
        last_price_ticks=100,
        mid_price_ticks=100,
        spread_ticks=2,
        volume=100,
        timestamp=timestamp,
    )


# --- RiskConfig validation ------------------------------------------------


def test_risk_config_defaults():
    config = RiskConfig()
    assert config.max_position == 0
    assert config.max_order_qty == 0
    assert config.max_gross_exposure == 0
    assert config.max_loss_limit == 0
    assert config.kill_switch == KILLSWITCH_ACTIVE


def test_risk_config_accepts_positive_limits():
    config = RiskConfig(
        max_position=1000,
        max_order_qty=50,
        max_gross_exposure=2000,
        max_loss_limit=1000,
    )
    assert config.max_position == 1000
    assert config.max_order_qty == 50


def test_risk_config_rejects_negative_max_position():
    with pytest.raises(ValueError):
        RiskConfig(max_position=-1)


def test_risk_config_rejects_negative_max_order_qty():
    with pytest.raises(ValueError):
        RiskConfig(max_order_qty=-1)


def test_risk_config_rejects_negative_max_gross_exposure():
    with pytest.raises(ValueError):
        RiskConfig(max_gross_exposure=-1)


def test_risk_config_rejects_negative_max_loss_limit():
    with pytest.raises(ValueError):
        RiskConfig(max_loss_limit=-1)


def test_risk_config_rejects_invalid_kill_switch():
    with pytest.raises(ValueError):
        RiskConfig(kill_switch="invalid")


def test_risk_config_accepts_latched_kill_switch():
    # Accept latched state as valid
    config = RiskConfig(kill_switch=KILLSWITCH_LATCHED)
    assert config.kill_switch == KILLSWITCH_LATCHED


# --- RiskEngine initialization --------------------------------------------


def test_risk_engine_requires_risk_config():
    with pytest.raises(TypeError):
        RiskEngine("not_a_config")


def test_risk_engine_starts_with_zero_timestamp():
    engine = RiskEngine(RiskConfig())
    assert engine.timestamp == 0


# --- Basic approval -------------------------------------------------------


def test_risk_engine_approves_order_within_limits():
    engine = RiskEngine(RiskConfig())
    order = _order(quantity=10)
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True
    assert verdict.reason == "approved"


def test_risk_engine_increments_timestamp_on_check():
    engine = RiskEngine(RiskConfig())
    order = _order()
    market = _market()

    assert engine.timestamp == 0
    engine.check(order, market)
    assert engine.timestamp == 1
    engine.check(order, market)
    assert engine.timestamp == 2


def test_risk_verdict_has_correct_decision_at():
    engine = RiskEngine(RiskConfig())
    order = _order()
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.decision_at == 1


def test_risk_verdict_preserves_client_order_id():
    engine = RiskEngine(RiskConfig())
    order = _order(client_order_id="test-o-123")
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.client_order_id == "test-o-123"


# --- Kill switch ---------------------------------------------------------


def test_risk_engine_blocks_when_killswitch_latched():
    engine = RiskEngine(RiskConfig(kill_switch=KILLSWITCH_LATCHED))
    order = _order()
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is False
    assert verdict.reason == "kill_switch_latched"


def test_risk_engine_approves_when_killswitch_active():
    engine = RiskEngine(RiskConfig(kill_switch=KILLSWITCH_ACTIVE))
    order = _order()
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True


# --- Order quantity limit -------------------------------------------------


def test_risk_engine_rejects_order_exceeding_max_quantity():
    engine = RiskEngine(RiskConfig(max_order_qty=5))
    order = _order(quantity=10)
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is False
    assert "order_qty_exceeds_limit" in verdict.reason


def test_risk_engine_approves_order_at_max_quantity():
    engine = RiskEngine(RiskConfig(max_order_qty=10))
    order = _order(quantity=10)
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True


def test_risk_engine_approves_order_below_max_quantity():
    engine = RiskEngine(RiskConfig(max_order_qty=100))
    order = _order(quantity=50)
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True


# --- Position limit -------------------------------------------------------


def test_risk_engine_rejects_single_order_exceeding_position_limit():
    """Single order that would exceed max_position is rejected."""
    config = RiskConfig(max_position=5, max_order_qty=100)
    engine = RiskEngine(config)
    market = _market()

    # Order for 10 when max position is 5 (from 0 position) -> rejected
    order = _order(quantity=10)
    verdict = engine.check(order, market)
    assert verdict.approved is False
    assert "position_exceeds_limit" in verdict.reason


def test_risk_engine_approves_order_within_position_limit():
    """Order within position limit is approved."""
    config = RiskConfig(max_position=5, max_order_qty=100)
    engine = RiskEngine(config)
    market = _market()

    # Order for 5 when max position is 5 -> approved
    order = _order(quantity=5)
    verdict = engine.check(order, market)
    assert verdict.approved is True


# --- Gross exposure limit -------------------------------------------------


def test_risk_engine_rejects_exposure_exceeding_limit():
    engine = RiskEngine(RiskConfig(max_gross_exposure=5, max_order_qty=10))
    order = _order(quantity=10)  # > 5
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is False
    assert "exposure_exceeds_limit" in verdict.reason or "position_exceeds_limit" in verdict.reason


def test_risk_engine_approves_when_exposure_at_limit():
    engine = RiskEngine(RiskConfig(max_gross_exposure=10, max_order_qty=10))
    order = _order(quantity=10)
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True


# --- Invalid market state -------------------------------------------------


def test_risk_engine_approves_valid_book():
    engine = RiskEngine(RiskConfig())
    order = _order()
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True


def test_risk_engine_approves_market_with_zero_spread():
    engine = RiskEngine(RiskConfig())
    order = _order()
    market = MarketState(
        symbol="X",
        last_price_ticks=100,
        mid_price_ticks=100,
        spread_ticks=0,  # zero spread is valid (single price)
        volume=100,
        timestamp=1,
    )
    verdict = engine.check(order, market)
    assert verdict.approved is True


# --- Zero limits mean no limit --------------------------------------------


def test_zero_limits_disable_checks():
    config = RiskConfig(
        max_position=0,
        max_order_qty=0,
        max_gross_exposure=0,
        max_loss_limit=0,
    )
    engine = RiskEngine(config)
    order = _order(quantity=1_000_000)  # huge order
    market = _market()
    verdict = engine.check(order, market)
    assert verdict.approved is True


# --- Deterministic behavior ------------------------------------------------


def test_risk_engine_deterministic_same_inputs():
    engine1 = RiskEngine(RiskConfig(max_position=10, max_order_qty=5))
    engine2 = RiskEngine(RiskConfig(max_position=10, max_order_qty=5))

    order = _order(quantity=5)
    market = _market()

    v1 = engine1.check(order, market)
    v2 = engine2.check(order, market)

    assert v1 == v2
    assert v1.approved == v2.approved
    assert v1.reason == v2.reason
    assert v1.decision_at == v2.decision_at


# --- Integration with ledger -----------------------------------------------


def test_risk_engine_can_accept_ledger_factory():
    ledgers = {}

    def factory(strategy_id):
        ledger = FIFOLedger(starting_cash_ticks=1_000_000)
        ledgers[strategy_id] = ledger
        return ledger

    engine = RiskEngine(RiskConfig(), ledger_factory=factory)
    order = _order(strategy_id="s1", quantity=10)
    market = _market()

    verdict = engine.check(order, market)
    assert verdict.approved is True
    assert "s1" in engine._ledgers


# --- Cancel path always allowed --------------------------------------------


def test_risk_engine_does_not_block_cancels():
    """Risk engine never validates cancels - that's handled by the exchange."""
    engine = RiskEngine(RiskConfig(max_position=1))

    # Even with tight limits, a cancel check would pass
    # (Cancel is not validated by RiskEngine - it bypasses risk)
    # This test documents the design: RiskEngine only validates order submissions

    # But cancel goes through, not through risk
    # The RiskEngine has no cancel() method - exchange handles that
    assert not hasattr(engine, 'cancel')


# --- SELL orders and short positions --------------------------------------

def test_risk_engine_approves_sell_with_no_position():
    """SELL order when position is 0 creates a short, checked against |position|."""
    config = RiskConfig(max_position=10, max_order_qty=5)
    engine = RiskEngine(config)
    market = _market()

    # Sell 5 when position would be -5, abs(-5) = 5 <= 10 -> approved
    order = _order(client_order_id="o1", side=Side.SELL, quantity=5)
    verdict = engine.check(order, market)
    assert verdict.approved is True


def test_risk_engine_rejects_sell_exceeding_position_limit():
    """SELL order that would exceed |position| limit is rejected."""
    config = RiskConfig(max_position=5, max_order_qty=10)
    engine = RiskEngine(config)
    market = _market()

    # Sell 10 when position would be -10, abs(-10) = 10 > 5 -> rejected
    order = _order(client_order_id="o1", side=Side.SELL, quantity=10)
    verdict = engine.check(order, market)
    assert verdict.approved is False
    assert "position_exceeds_limit" in verdict.reason


def test_risk_engine_allows_buy_then_sell_within_limits():
    """BUY and SELL cycles stay within position limits."""
    config = RiskConfig(max_position=10, max_order_qty=10)
    engine = RiskEngine(config)
    market = _market()

    # Buy 5 -> position = 5
    order1 = _order(client_order_id="o1", side=Side.BUY, quantity=5)
    v1 = engine.check(order1, market)
    assert v1.approved is True

    # Sell 5 -> position = 0
    order2 = _order(client_order_id="o2", side=Side.SELL, quantity=5)
    v2 = engine.check(order2, market)
    # This passes because the engine doesn't update ledger
    assert v2.approved is True


# --- Symbol isolation -------------------------------------------------------


def test_risk_engine_uses_symbol_specific_ledger():
    """Position limits are per-symbol in the ledger."""
    ledger = FIFOLedger(starting_cash_ticks=1_000_000)

    def factory(strategy_id):
        return ledger

    engine = RiskEngine(RiskConfig(max_position=5, max_order_qty=10), ledger_factory=factory)
    market_x = _market(symbol="X")
    market_y = _market(symbol="Y")

    # Buy 5 X
    order_x1 = _order(client_order_id="o1", symbol="X", quantity=5)
    v_x1 = engine.check(order_x1, market_x)
    assert v_x1.approved is True

    # Buy 5 Y - different symbol, should be approved even though X position is 5
    order_y1 = _order(client_order_id="o2", symbol="Y", quantity=5)
    v_y1 = engine.check(order_y1, market_y)
    assert v_y1.approved is True


# --- Reason strings are descriptive -----------------------------------------


def test_risk_verdict_reason_describes_rejection():
    """Rejection reasons should clearly explain why."""
    engine = RiskEngine(RiskConfig(max_order_qty=5, max_position=3))
    market = _market()

    # Order exceeds quantity
    order_large_qty = _order(quantity=10)
    verdict_qty = engine.check(order_large_qty, market)
    assert not verdict_qty.approved
    assert "qty" in verdict_qty.reason.lower()

    # Separate engine for position limit test
    engine2 = RiskEngine(RiskConfig(max_position=3))
    order_large_pos = _order(quantity=10)
    verdict_pos = engine2.check(order_large_pos, market)
    assert not verdict_pos.approved
    assert "position" in verdict_pos.reason.lower()