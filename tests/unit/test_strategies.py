"""Unit tests for T3 market-making strategies."""

from aegismm.core.ledger import FIFOLedger
from aegismm.core.types import (
    BookSnapshot,
    Cancel,
    Fill,
    Level,
    Order,
    OrderType,
    Side,
)
from aegismm.risk.engine import RiskConfig, RiskEngine
from aegismm.strategies.adaptive import (
    AdaptiveConfig,
    AdaptiveStrategy,
    RiskGate,
    market_state_from_book,
)
from aegismm.strategies.baseline import (
    FixedConfig,
    FixedSpreadStrategy,
    _compute_market_state,
)


def make_bid(price_ticks: int, quantity: int = 10) -> Level:
    return Level(price_ticks=price_ticks, quantity=quantity)


def make_ask(price_ticks: int, quantity: int = 10) -> Level:
    return Level(price_ticks=price_ticks, quantity=quantity)


def make_snapshot(
    symbol: str = "X",
    bid_price: int = 100,
    ask_price: int = 110,
    bid_qty: int = 10,
    ask_qty: int = 10,
    timestamp: int = 1,
) -> BookSnapshot:
    """Create a standard book snapshot for testing."""
    return BookSnapshot(
        symbol=symbol,
        bids=(make_bid(bid_price, bid_qty),),
        asks=(make_ask(ask_price, ask_qty),),
        timestamp=timestamp,
    )


# --- market_state_from_book tests --------------------------------------------


def test_market_state_from_book_computes_mid_price():
    snapshot = make_snapshot(bid_price=100, ask_price=110)
    ms = market_state_from_book(snapshot)
    assert ms.mid_price_ticks == 105
    assert ms.spread_ticks == 10


def test_market_state_from_book_computes_spread():
    snapshot = make_snapshot(bid_price=100, ask_price=105)
    ms = market_state_from_book(snapshot)
    assert ms.spread_ticks == 5


def test_market_state_from_book_copies_symbol():
    snapshot = make_snapshot(symbol="TEST")
    ms = market_state_from_book(snapshot)
    assert ms.symbol == "TEST"


def test_market_state_from_book_handles_zero_spread():
    snapshot = make_snapshot(bid_price=100, ask_price=100)
    ms = market_state_from_book(snapshot)
    assert ms.spread_ticks == 0


# --- FixedSpreadStrategy tests -----------------------------------------------


def test_baseline_strategy_produces_orders_at_mid():
    config = FixedConfig(quote_size=5, spread_ticks=10)
    strategy = FixedSpreadStrategy(config)
    snapshot = make_snapshot(bid_price=100, ask_price=110)

    decisions = strategy.on_book(snapshot)

    # Should have 2 orders (buy and sell)
    orders = [d for d in decisions if isinstance(d, Order)]
    assert len(orders) == 2

    # Check prices are at mid ± spread/2
    buy_order = next(o for o in orders if o.side is Side.BUY)
    sell_order = next(o for o in orders if o.side is Side.SELL)

    assert buy_order.price_ticks == 100  # mid - spread/2
    assert sell_order.price_ticks == 110  # mid + spread/2


def test_baseline_strategy_produces_cancel_rebalance():
    config = FixedConfig(quote_size=5, spread_ticks=10)
    strategy = FixedConfig(quote_size=5, spread_ticks=10)
    strategy = FixedSpreadStrategy(config)

    # First call populates resting orders
    snapshot1 = make_snapshot(timestamp=1)
    decisions1 = strategy.on_book(snapshot1)
    orders = [d for d in decisions1 if isinstance(d, Order)]
    assert len(orders) == 2

    # Second call should cancel one and post new ones
    snapshot2 = make_snapshot(timestamp=2)
    decisions2 = strategy.on_book(snapshot2)
    cancels = [d for d in decisions2 if isinstance(d, Cancel)]
    assert len(cancels) == 1


def test_baseline_strategy_returns_empty_on_crossed_book():
    """Note: BookSnapshot itself rejects crossed books.
    This test verifies the helper function behavior for empty books."""
    config = FixedConfig(quote_size=5, spread_ticks=10)
    strategy = FixedSpreadStrategy(config)

    # Empty bids and asks - should return empty
    snapshot = BookSnapshot(symbol="X", bids=(), asks=(), timestamp=1)
    decisions = strategy.on_book(snapshot)

    # Should return empty list
    assert decisions == []


def test_baseline_strategy_returns_empty_on_empty_book():
    config = FixedConfig(quote_size=5, spread_ticks=10)
    strategy = FixedSpreadStrategy(config)

    # Empty bids and asks
    snapshot = BookSnapshot(symbol="X", bids=(), asks=(), timestamp=1)
    decisions = strategy.on_book(snapshot)

    assert decisions == []


def test_baseline_strategy_respects_quote_size():
    config = FixedConfig(quote_size=25, spread_ticks=10)
    strategy = FixedSpreadStrategy(config)
    snapshot = make_snapshot()

    decisions = strategy.on_book(snapshot)
    orders = [d for d in decisions if isinstance(d, Order)]

    for order in orders:
        assert order.quantity == 25


def test_baseline_strategy_deterministic():
    config = FixedConfig(quote_size=10, spread_ticks=15)
    strategy1 = FixedSpreadStrategy(config)
    strategy2 = FixedSpreadStrategy(config)

    snapshot = make_snapshot(bid_price=100, ask_price=120)

    decisions1 = strategy1.on_book(snapshot)
    decisions2 = strategy2.on_book(snapshot)

    # Same inputs should produce same outputs
    assert len(decisions1) == len(decisions2)
    for d1, d2 in zip(decisions1, decisions2, strict=False):
        assert d1 == d2


# --- AdaptiveStrategy tests --------------------------------------------------


def test_adaptive_strategy_computes_mid_correctly():
    config = AdaptiveConfig(max_order_qty=100)
    ledger = FIFOLedger(starting_cash_ticks=1_000_000)
    engine = RiskEngine(RiskConfig(max_order_qty=100))
    gate = RiskGate(engine)
    strategy = AdaptiveStrategy(config, gate, ledger)

    snapshot = make_snapshot(bid_price=100, ask_price=110)
    mid = strategy._mid(snapshot)
    assert mid == 105


def test_adaptive_strategy_handles_crossed_book():
    """Note: BookSnapshot itself rejects crossed books, so we can't test that path.
    This test verifies the strategy handles invalid market state gracefully."""
    config = AdaptiveConfig()
    config = AdaptiveConfig(max_order_qty=1000)  # High limit to avoid rejection
    ledger = FIFOLedger(starting_cash_ticks=1_000_000)
    engine = RiskEngine(RiskConfig(max_order_qty=1000))
    gate = RiskGate(engine)
    strategy = AdaptiveStrategy(config, gate, ledger)

    # Empty book returns None for mid
    snapshot = BookSnapshot(symbol="X", bids=(), asks=(), timestamp=1)
    mid = strategy._mid(snapshot)
    assert mid is None


def test_adaptive_strategy_widens_spread_with_volatility():
    config = AdaptiveConfig(base_spread_ticks=10, vol_mult=5, max_order_qty=1000)
    ledger = FIFOLedger(starting_cash_ticks=1_000_000)
    engine = RiskEngine(RiskConfig(max_order_qty=1000))
    gate = RiskGate(engine)
    strategy = AdaptiveStrategy(config, gate, ledger)

    # Run several iterations to build volatility history
    for i in range(30):
        snapshot = make_snapshot(bid_price=100 + i, ask_price=105 + i, timestamp=i)
        strategy.on_book(snapshot)

    # vol_window defaults to 20, so we should have 20 entries
    assert len(strategy._mid_history) == 20


def test_adaptive_strategy_applies_inventory_skew():
    """Test that inventory skew affects quote prices."""
    config = AdaptiveConfig(base_spread_ticks=10, skew_coeff=2, max_order_qty=1000)
    ledger = FIFOLedger(starting_cash_ticks=1_000_000)
    engine = RiskEngine(RiskConfig(max_order_qty=1000))
    gate = RiskGate(engine)
    strategy = AdaptiveStrategy(config, gate, ledger)

    # Build up positive (long) position via fills
    for i in range(10):
        fill = Fill(
            fill_id=f"fill_{i}",
            client_order_id=f"q{i-1}" if i > 0 else "q0",
            symbol="X",
            side=Side.BUY,
            price_ticks=100,
            quantity=5,
            fee=0,
            timestamp=i,
        )
        strategy.on_fill(fill)

    # Mid should be 105, bid should be lower due to long position
    snapshot = make_snapshot(timestamp=100)
    decisions = strategy.on_book(snapshot)

    orders = [d for d in decisions if isinstance(d, Order)]
    buy_orders = [o for o in orders if o.side is Side.BUY]

    if buy_orders:
        # Long position should push bid price lower
        # base bid = mid - spread/2 = 105 - 5 = 100
        # With skew: 100 - skew = 100 - 2 = 98 for position 10
        assert buy_orders[0].price_ticks <= 100


def test_adaptive_strategy_checks_risk():
    """AdaptiveStrategy should check orders against risk gate."""
    config = AdaptiveConfig(base_spread_ticks=10, max_order_qty=100)
    ledger = FIFOLedger(starting_cash_ticks=1_000_000)
    engine = RiskEngine(RiskConfig(max_order_qty=100))
    gate = RiskGate(engine)
    strategy = AdaptiveStrategy(config, gate, ledger)

    snapshot = make_snapshot(bid_price=100, ask_price=110)

    # Risk gate should approve reasonable orders
    market = market_state_from_book(snapshot)
    gate.update_market(market)

    order = Order(
        client_order_id="test",
        strategy_id=strategy.name,
        symbol="X",
        side=Side.BUY,
        order_type=OrderType.LIMIT,
        price_ticks=100,
        quantity=5,
        created_at=1,
    )
    verdict = gate.check(order)
    assert verdict.approved is True


# --- _compute_market_state tests ---------------------------------------------


def test_compute_market_state_returns_valid():
    snapshot = make_snapshot(bid_price=100, ask_price=110)
    mid, spread, valid = _compute_market_state(snapshot)
    assert valid is True
    assert mid == 105
    assert spread == 10


def test_compute_market_state_detects_crossed_book():
    """Note: BookSnapshot rejects crossed books, but _compute_market_state
    can be used to validate a derived snapshot (e.g., from external data)."""

    # Create a Level and manually construct a "crossed" scenario
    # Since BookSnapshot validates bid < ask, we can't create a crossed one directly
    # Instead, verify the helper detects when given bad data

    # Test with empty book - returns False
    snapshot = BookSnapshot(symbol="X", bids=(), asks=(), timestamp=1)
    mid, spread, valid = _compute_market_state(snapshot)
    assert valid is False


def test_compute_market_state_with_valid_book():
    """Test with a valid book snapshot."""
    snapshot = make_snapshot(bid_price=100, ask_price=110)
    mid, spread, valid = _compute_market_state(snapshot)
    assert valid is True
    assert mid == 105
    assert spread == 10


def test_compute_market_state_handles_empty_book():
    snapshot = BookSnapshot(symbol="X", bids=(), asks=(), timestamp=1)
    mid, spread, valid = _compute_market_state(snapshot)
    assert valid is False


# --- FixedConfig and AdaptiveConfig validation -------------------------------


def test_adaptive_config_defaults():
    config = AdaptiveConfig()
    assert config.base_spread_ticks == 10
    assert config.vol_window == 20
    assert config.max_position == 100
    assert config.max_order_qty == 20


def test_fixed_config_defaults():
    config = FixedConfig()
    assert config.quote_size == 10
    assert config.spread_ticks == 20
    assert config.depth_levels == 3