"""Regression tests for inventory synchronization between engine and strategy ledgers.

These tests verify that maker fills are delivered exactly once to the
strategy ledger via on_fill(), ensuring inventory positions stay consistent.

Scope: inventory synchronization only. No toxicity model or randomized controls.
"""

from __future__ import annotations

import pytest

from aegismm.core.ledger import FIFOLedger, LedgerError
from aegismm.core.types import Fill, Side
from aegismm.exchange.engine import ExchangeEngine
from aegismm.exchange.fees import FeeConfig
from aegismm.risk.engine import RiskConfig, RiskEngine
from aegismm.strategies.adaptive import AdaptiveConfig, AdaptiveStrategy, RiskGate

# Test constants
TEST_SYMBOL = "SIM-1"
TEST_CASH = 1_000_000
NO_FEES = FeeConfig()  # Default = zero fees


class TestInventorySynchronization:
    """Tests for engine↔strategy ledger sync via on_fill."""

    def setup_method(self):
        """Create fresh engine and strategy for each test."""
        self.config = AdaptiveConfig(
            base_spread_ticks=10,
            vol_window=20,
            max_position=100,
            skew_coeff=2,
        )
        self.risk_engine = RiskEngine(RiskConfig(max_order_qty=50))
        self.gate = RiskGate(self.risk_engine)
        self.strategy_ledger = FIFOLedger(starting_cash_ticks=TEST_CASH)
        self.strategy = AdaptiveStrategy(self.config, self.gate, self.strategy_ledger)

        self.engine = ExchangeEngine(symbol=TEST_SYMBOL, fees=NO_FEES)
        self.engine.register_participant("adaptive_mm", TEST_CASH)
        self.engine.register_participant("flow", TEST_CASH)

    def test_maker_fill_delivered_to_strategy_ledger(self):
        """A maker fill appears in strategy ledger after on_fill()."""
        engine_ledger = self.engine.ledger("adaptive_mm")
        engine_pos_before = engine_ledger.position(TEST_SYMBOL).net
        strat_pos_before = self.strategy_ledger.position(TEST_SYMBOL).net

        # Simulate a maker fill via on_fill
        maker_fill = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.BUY,
            price_ticks=100,
            quantity=10,
            fee=0,
            timestamp=0,
        )
        self.strategy.on_fill(maker_fill)

        engine_pos_after = engine_ledger.position(TEST_SYMBOL).net
        strat_pos_after = self.strategy_ledger.position(TEST_SYMBOL).net

        # Engine ledger is unchanged (on_fill only affects strategy ledger)
        assert engine_pos_after == engine_pos_before
        # Strategy ledger reflects the fill
        assert strat_pos_after == strat_pos_before + 10

    def test_inventory_position_matches_engine_after_run(self):
        """After fills, strategy inventory matches the authoritative engine inventory."""
        from aegismm.core.types import Order, OrderType, TimeInForce

        # Rest an MM bid at 98 and ask at 102
        for side, px, oid in ((Side.BUY, 98, "mmbid"), (Side.SELL, 102, "mmask")):
            self.engine.submit_order(
                Order(
                    client_order_id=oid,
                    strategy_id="adaptive_mm",
                    symbol=TEST_SYMBOL,
                    side=side,
                    order_type=OrderType.LIMIT,
                    price_ticks=px,
                    quantity=10,
                    created_at=0,
                )
            )

        # Two taker market orders: a SELL hits the MM bid (MM buys 10 @ 98),
        # a BUY hits the MM ask (MM sells 10 @ 102). Runner-style cursor delivery.
        cursor = 0
        for ts, side in ((1, Side.SELL), (2, Side.BUY)):
            self.engine.submit_order(
                Order(
                    client_order_id=f"t{ts}",
                    strategy_id="flow",
                    symbol=TEST_SYMBOL,
                    side=side,
                    order_type=OrderType.MARKET,
                    price_ticks=None,
                    quantity=10,
                    created_at=ts,
                    time_in_force=TimeInForce.IOC,
                )
            )
            for mf in self.engine.maker_fills[cursor:]:
                self.strategy.on_fill(mf)
            cursor = len(self.engine.maker_fills)

        # Exactly two maker fills, each delivered once
        assert len(self.engine.maker_fills) == 2
        assert cursor == 2

        # Inventory: bought 10, sold 10 => flat, and both ledgers agree
        engine_pos = self.engine.ledger("adaptive_mm").position(TEST_SYMBOL).net
        strat_pos = self.strategy_ledger.position(TEST_SYMBOL).net
        assert engine_pos == strat_pos == 0

        # Realized PnL: closed the long lot opened at 98 at 102 => (102-98)*10
        assert self.strategy_ledger.realized_pnl == 40
        assert self.engine.ledger("adaptive_mm").realized_pnl == 40

    def test_multiple_maker_fills_one_tick(self):
        """Multiple fills in one tick are all delivered exactly once."""
        # Create multiple maker fills
        fills = [
            Fill(
                fill_id=f"m{i}",
                client_order_id="a0",
                symbol=TEST_SYMBOL,
                side=Side.BUY if i % 2 == 0 else Side.SELL,
                price_ticks=100,
                quantity=5,
                fee=0,
                timestamp=0,
            )
            for i in range(3)
        ]

        pos_before = self.strategy_ledger.position(TEST_SYMBOL).net
        for f in fills:
            self.strategy.on_fill(f)

        # Net position: buy 5, sell 5, buy 5 = +5
        pos_after = self.strategy_ledger.position(TEST_SYMBOL).net
        assert pos_after == pos_before + 5

    def test_duplicate_fill_rejected(self):
        """Re-delivering a fill with the same fill_id is a no-op (by id, not object)."""
        fill = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.BUY,
            price_ticks=100,
            quantity=10,
            fee=0,
            timestamp=0,
        )

        # First call applies the fill
        self.strategy.on_fill(fill)
        pos_after_first = self.strategy_ledger.position(TEST_SYMBOL).net

        # A *different* Fill instance with the same fill_id is also a no-op:
        # the guard keys off fill_id, not object identity.
        duplicate = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.BUY,
            price_ticks=100,
            quantity=10,
            fee=0,
            timestamp=0,
        )
        self.strategy.on_fill(duplicate)
        pos_after_second = self.strategy_ledger.position(TEST_SYMBOL).net

        # Exactly one application, regardless of re-delivery
        assert pos_after_first == pos_after_second == 10

    def test_cash_constraint_surfaces(self):
        """A fill that would drive the strategy ledger's cash negative is not
        silently swallowed — the LedgerError propagates to the caller."""
        # 11,000 units @ 100 = 1,100,000 > TEST_CASH = 1,000,000
        over_sized = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.BUY,
            price_ticks=100,
            quantity=11_000,
            fee=0,
            timestamp=0,
        )
        with pytest.raises(LedgerError):
            self.strategy.on_fill(over_sized)

    def test_failed_fill_not_partially_applied(self):
        """A rejected fill leaves the ledger unchanged (no partial state)."""
        cash_before = self.strategy_ledger.cash
        pos_before = self.strategy_ledger.position(TEST_SYMBOL).net
        over_sized = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.BUY,
            price_ticks=100,
            quantity=11_000,
            fee=0,
            timestamp=0,
        )
        with pytest.raises(LedgerError):
            self.strategy.on_fill(over_sized)
        assert self.strategy_ledger.cash == cash_before
        assert self.strategy_ledger.position(TEST_SYMBOL).net == pos_before

    def test_cash_and_fees_reconcile(self):
        """Cash and fees are accounted per-fill to both ledgers."""
        # Engine ledger starts with the same cash
        engine_ledger = self.engine.ledger("adaptive_mm")
        engine_cash_before = engine_ledger.cash
        strat_cash_before = self.strategy_ledger.cash

        # Maker sell: receive cash (price * qty); the fill's fee is the
        # non-negative fee charged to the maker (rebates are tracked
        # separately by the engine, not inside Fill).
        maker_fill = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.SELL,
            price_ticks=100,
            quantity=10,
            fee=2,
            timestamp=0,
        )
        self.strategy.on_fill(maker_fill)

        # Engine ledger: cash unchanged (on_fill only touches the strategy ledger)
        assert engine_ledger.cash == engine_cash_before
        # Strategy ledger: +1000 gross proceeds, -2 fee
        assert self.strategy_ledger.cash == strat_cash_before + 1000 - 2
        assert self.strategy_ledger.total_fees == 2

    def test_position_bound_quote_suppression(self):
        """Quotes are suppressed when position exceeds bound."""
        # Drive position high via fills
        high_position = 150  # Exceeds max_position=100
        for i in range(high_position):
            fill = Fill(
                fill_id=f"m{i}",
                client_order_id="a0",
                symbol=TEST_SYMBOL,
                side=Side.BUY,
                price_ticks=100,
                quantity=1,
                fee=0,
                timestamp=i,
            )
            self.strategy.on_fill(fill)

        position = self.strategy_ledger.position(TEST_SYMBOL).net
        assert position == high_position

        # Quote size should be reduced near the bound
        size = self.strategy._quote_size(position, Side.BUY)
        assert size < self.config.base_size

    def test_realized_pnl_includes_fifo(self):
        """Realized PnL is calculated via FIFO matching."""
        # Open a long position
        long_fill = Fill(
            fill_id="m1",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.BUY,
            price_ticks=100,
            quantity=10,
            fee=0,
            timestamp=0,
        )
        self.strategy.on_fill(long_fill)

        # Close with a sell at higher price (profit)
        close_fill = Fill(
            fill_id="m2",
            client_order_id="a0",
            symbol=TEST_SYMBOL,
            side=Side.SELL,
            price_ticks=110,
            quantity=10,
            fee=0,
            timestamp=10,
        )
        self.strategy.on_fill(close_fill)

        # Realized PnL = (110 - 100) * 10 = 100
        assert self.strategy_ledger.realized_pnl == 100
        # Position is flat
        assert self.strategy_ledger.position(TEST_SYMBOL).net == 0


class TestStrategyVsLedgerInventory:
    """Compare strategy vs engine ledger inventory for the first fills."""

    def setup_method(self):
        """Create fresh engine and strategy for each test."""
        from aegismm.core.types import Order, OrderType

        self.config = AdaptiveConfig(
            base_spread_ticks=20,
            vol_window=20,
            max_position=100,
            skew_coeff=2,
        )
        self.risk_engine = RiskEngine(RiskConfig(max_order_qty=50))
        self.gate = RiskGate(self.risk_engine)
        self.strategy_ledger = FIFOLedger(starting_cash_ticks=TEST_CASH)
        self.strategy = AdaptiveStrategy(self.config, self.gate, self.strategy_ledger)

        self.engine = ExchangeEngine(symbol=TEST_SYMBOL, fees=NO_FEES)
        self.engine.register_participant("adaptive_mm", TEST_CASH)
        self.engine.register_participant("flow", TEST_CASH)

        # Place resting MM quotes
        for side, px, oid in (
            (Side.BUY, 98, "mmbid"),
            (Side.SELL, 102, "mmask"),
            (Side.BUY, 96, "mmbid2"),
            (Side.SELL, 104, "mmask2"),
            (Side.BUY, 94, "mmbid3"),
            (Side.SELL, 106, "mmask3"),
            (Side.BUY, 92, "mmbid4"),
            (Side.SELL, 108, "mmask4"),
            (Side.BUY, 90, "mmbid5"),
            (Side.SELL, 110, "mmask5"),
        ):
            self.engine.submit_order(
                Order(
                    client_order_id=oid,
                    strategy_id="adaptive_mm",
                    symbol=TEST_SYMBOL,
                    side=side,
                    order_type=OrderType.LIMIT,
                    price_ticks=px,
                    quantity=10,
                    created_at=0,
                )
            )

    def test_first_10_fills_strategy_vs_engine_inventory(self):
        """Show the first 10 fills' strategy vs engine inventory side by side.

        In production the runner delivers fills via a monotonic cursor,
        but this test demonstrates the mapping works at the unit level.
        """
        from aegismm.core.types import Order, OrderType, TimeInForce

        # Place resting MM quotes at 98 (bid) and 102 (ask)
        self.engine.submit_order(
            Order(
                client_order_id="bid0",
                strategy_id="adaptive_mm",
                symbol=TEST_SYMBOL,
                side=Side.BUY,
                order_type=OrderType.LIMIT,
                price_ticks=98,
                quantity=10,
                created_at=0,
            )
        )
        self.engine.submit_order(
            Order(
                client_order_id="ask0",
                strategy_id="adaptive_mm",
                symbol=TEST_SYMBOL,
                side=Side.SELL,
                order_type=OrderType.LIMIT,
                price_ticks=102,
                quantity=10,
                created_at=0,
            )
        )

        # Execute 10 taker orders that hit the MM quotes (alternating bid/ask)
        # Prices: 100 (mid), varying quantities
        fill_data = [
            (Side.SELL, 100, 10),  # hit bid: MM buys 10 @98
            (Side.BUY, 100, 10),   # hit ask: MM sells 10 @102
            (Side.SELL, 99, 5),    # hit bid: MM buys 5 @98
            (Side.BUY, 101, 5),    # hit ask: MM sells 5 @102
            (Side.SELL, 99, 3),    # hit bid: MM buys 3 @98
            (Side.BUY, 101, 3),    # hit ask: MM sells 3 @102
            (Side.SELL, 100, 7),   # hit bid: MM buys 7 @98
            (Side.BUY, 100, 7),   # hit ask: MM sells 7 @102
            (Side.SELL, 98, 4),    # hit bid: MM buys 4 @98
            (Side.BUY, 102, 4),   # hit ask: MM sells 4 @102
        ]

        print("\nFirst 10 fills: strategy vs engine inventory (net position ticks)")
        print(f"{'fill':<8} {'side':<6} {'qty':>4} {'strat_pos':>10} {'eng_pos':>8}")
        print("-" * 40)

        cursor = 0
        for i, (taker_side, _taker_px, qty) in enumerate(fill_data):
            taker_order = Order(
                client_order_id=f"taker{i}",
                strategy_id="flow",
                symbol=TEST_SYMBOL,
                side=taker_side,
                order_type=OrderType.MARKET,
                price_ticks=None,
                quantity=qty,
                created_at=i,
                time_in_force=TimeInForce.IOC,
            )
            self.engine.submit_order(taker_order)

            # Deliver maker fills to strategy ledger
            for mf in self.engine.maker_fills[cursor:]:
                self.strategy.on_fill(mf)
            cursor = len(self.engine.maker_fills)

            strat_pos = self.strategy_ledger.position(TEST_SYMBOL).net
            eng_pos = self.engine.ledger("adaptive_mm").position(TEST_SYMBOL).net
            print(f"f{i:<7} {taker_side.name:<6} {qty:>4} {strat_pos:>10} {eng_pos:>8}")
            assert strat_pos == eng_pos  # inventory must stay in sync

        # After 10 fills: 10+5+3+7+4 = 29 bought, 10+5+3+7+4 = 29 sold => flat
        assert self.strategy_ledger.position(TEST_SYMBOL).net == 0
        assert self.engine.ledger("adaptive_mm").position(TEST_SYMBOL).net == 0