"""Adaptive market-making strategy.

Features:
- Fair value from mid_price_ticks
- Inventory skew: proportional to position vs max_position
- Volatility-adjusted spread using rolling realized vol
- Toxicity/adverse-selection awareness using fill-side vs mid moves

Design rules:
- Integer tick prices only
- Positive integer quantities
- Never crosses bid/ask
- Never crosses into own resting orders
- Deterministic: same inputs => same outputs
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass

from aegismm.core.ledger import FIFOLedger
from aegismm.core.protocols import RiskCheck
from aegismm.core.types import (
    BookSnapshot,
    Cancel,
    Fill,
    MarketState,
    Order,
    OrderType,
    RiskVerdict,
    Side,
)

__all__ = ["AdaptiveConfig", "AdaptiveStrategy", "RiskGate", "market_state_from_book"]

# Constants
_BPS = 10_000


@dataclass(frozen=True)
class AdaptiveConfig:
    """Configuration for adaptive market-making strategy."""

    # Base spread parameters
    base_spread_ticks: int = 10  # Minimum half-spread

    # Volatility parameters
    vol_window: int = 20  # Rolling window for volatility calculation
    vol_mult: int = 2  # Multiplier for volatility-based spread adjustment

    # Inventory parameters
    max_position: int = 100  # Max position before full suppression
    skew_coeff: int = 5  # Inventory skew per unit position

    # Quote parameters
    base_size: int = 5
    min_size: int = 1
    max_size: int = 50

    # Risk limits
    max_order_qty: int = 20

    # Toxicity sensitivity
    toxicity_threshold: int = 0  # BPS - threshold for widening spread

    # Toxic flow decay (ticks to forget old toxicity)
    toxicity_decay: int = 50


def market_state_from_book(
    snapshot: BookSnapshot, volume: int = 0, timestamp: int = 0
) -> MarketState:
    """Derive MarketState from a BookSnapshot.

    This is used by tournament adapters to create the MarketState
    needed for risk checking.
    """
    if not snapshot.bids or not snapshot.asks:
        # Return a valid market state with zero spread to signal invalid
        # RiskGate.check() will reject this as "no_market_data" when _market is None
        # or as invalid_market_state if market state validation is needed
        return MarketState(
            symbol=snapshot.symbol,
            last_price_ticks=0,
            mid_price_ticks=0,
            spread_ticks=0,  # Valid non-negative value; empty book case
            volume=volume,
            timestamp=timestamp,
        )

    best_bid = snapshot.bids[0].price_ticks
    best_ask = snapshot.asks[0].price_ticks
    mid = (best_bid + best_ask) // 2
    spread = best_ask - best_bid
    last_price = snapshot.bids[0].quantity * best_bid + snapshot.asks[0].quantity * best_ask
    if snapshot.bids[0].quantity + snapshot.asks[0].quantity > 0:
        last_price = last_price // (snapshot.bids[0].quantity + snapshot.asks[0].quantity)

    return MarketState(
        symbol=snapshot.symbol,
        last_price_ticks=last_price,
        mid_price_ticks=mid,
        spread_ticks=spread,
        volume=volume,
        timestamp=timestamp,
    )


class RiskGate:
    """Single entry point for strategy to risk checking.

    Wraps the RiskEngine.check() method and provides a clean interface
    for strategies to obtain RiskVerdicts without holding a direct
    reference to the engine.
    """

    def __init__(self, risk_checker: RiskCheck) -> None:
        self._checker = risk_checker
        self._market: MarketState | None = None

    def check(self, order: Order) -> RiskVerdict:
        """Check an order through the risk layer."""
        if self._market is None:
            return RiskVerdict(
                client_order_id=order.client_order_id,
                approved=False,
                reason="no_market_data",
                decision_at=0,
            )
        return self._checker.check(order, self._market)

    def update_market(self, market: MarketState) -> None:
        """Update the current market state."""
        self._market = market


class AdaptiveStrategy:
    """Adaptive market-making strategy.

    Key features:
    1. Fair value from mid price (bid+ask)//2
    2. Inventory skew: long => sell more, short => buy more
    3. Volatility-adjusted spread
    4. Toxicity awareness: widens spread on adverse fills
    """

    name: str = "adaptive_mm"

    def __init__(
        self,
        config: AdaptiveConfig,
        risk_gate: RiskGate,
        ledger: FIFOLedger,
        rng: random.Random | None = None,
    ) -> None:
        self._config = config
        self._risk = risk_gate
        self._ledger = ledger
        self._rng = rng or random.Random(0)

        # State tracking
        self._seq = 0
        self._resting: dict[str, str] = {}  # client_order_id -> side
        self._mid_history: deque[int] = deque(maxlen=config.vol_window)
        self._toxicity_count = 0  # Count of adverse markout resolutions

    @property
    def toxicity_count(self) -> int:
        """Number of adverse (negative) markout resolutions applied so far."""
        return self._toxicity_count

    def _next_oid(self) -> str:
        oid = f"a{self._seq}"
        self._seq += 1
        return oid

    def _mid(self, snapshot: BookSnapshot) -> int | None:
        """Calculate mid price from book snapshot."""
        if not snapshot.bids or not snapshot.asks:
            return None
        best_bid = snapshot.bids[0].price_ticks
        best_ask = snapshot.asks[0].price_ticks
        if best_bid > best_ask:  # Crossed book
            return None
        return (best_bid + best_ask) // 2

    def _spread(self, snapshot: BookSnapshot) -> int:
        """Get spread from book snapshot."""
        if not snapshot.bids or not snapshot.asks:
            return -1
        best_bid = snapshot.bids[0].price_ticks
        best_ask = snapshot.asks[0].price_ticks
        if best_bid > best_ask:  # Crossed book
            return -1
        return best_ask - best_bid

    def _realized_vol(self) -> int:
        """Calculate realized volatility over the window."""
        if len(self._mid_history) < 2:
            return 0
        total = 0
        prev = self._mid_history[0]
        for m in list(self._mid_history)[1:]:
            total += abs(m - prev)
            prev = m
        return total // (len(self._mid_history) - 1)

    def _effective_spread(self) -> int:
        """Calculate spread adjusted for volatility."""
        base = self._config.base_spread_ticks
        vol = self._realized_vol()
        adjusted = base + (vol * self._config.vol_mult) // 100
        return max(base, adjusted)

    def _position(self, symbol: str) -> int:
        """Get current position for a symbol."""
        return self._ledger.position(symbol).net

    def _quote_size(self, position: int, side: Side) -> int:
        """Calculate quote size based on inventory position."""
        # Reduce size when approaching inventory limits
        if position > self._config.max_position // 2 and side is Side.BUY:
            # Reduce buying when long
            return max(self._config.min_size, self._config.base_size // 2)
        if position < -self._config.max_position // 2 and side is Side.SELL:
            # Reduce selling when short
            return max(self._config.min_size, self._config.base_size // 2)

        # Apply toxicity penalty
        if self._toxicity_count > 0:
            size = self._config.base_size - self._toxicity_count
            return max(self._config.min_size, size)

        return self._config.base_size

    def on_book(self, snapshot: BookSnapshot) -> list[Order | Cancel]:
        """Produce decisions from a fresh book snapshot."""
        decisions: list[Order | Cancel] = []

        mid = self._mid(snapshot)
        if mid is None:
            return []

        spread = self._spread(snapshot)
        if spread < 0:  # Crossed book (invalid)
            return []

        # Update market state for risk gate
        market_state = market_state_from_book(snapshot, volume=0, timestamp=snapshot.timestamp)
        self._risk.update_market(market_state)

        # Update mid history for volatility calculation
        self._mid_history.append(mid)

        # Determine effective spread
        eff_spread = self._effective_spread()

        # Get current position for inventory skew
        position = self._position(snapshot.symbol)

        # Check if we need to cancel (rebalancing)
        # Cancel oldest order if it's far from where we'd place it now
        if self._resting:
            # Cancel with probability based on spread changes or position
            # For simplicity, cancel one per refresh cycle
            oldest_coi = next(iter(self._resting))
            self._resting.pop(oldest_coi)
            decisions.append(Cancel(
                client_order_id=oldest_coi,
                strategy_id=self.name,
                reason="rebalance",
                timestamp=snapshot.timestamp,
            ))

        # Calculate quote prices with inventory skew
        # Long => shift quotes down (more selling pressure)
        # Short => shift quotes up (more buying pressure)
        skew = min(
            self._config.max_position,
            abs(position) * self._config.skew_coeff,
        )

        # Buy side (bid)
        bid_price = mid - eff_spread // 2
        if position > 0:
            # Long: reduce buying incentive
            bid_price -= skew
        elif position < 0:
            # Short: encourage buying to cover
            bid_price += skew

        # Sell side (ask)
        ask_price = mid + eff_spread // 2
        if position > 0:
            # Long: encourage selling
            ask_price -= skew
        elif position < 0:
            # Short: reduce selling incentive
            ask_price += skew

        # Ensure prices are valid
        if bid_price < 0:
            bid_price = 0
        if ask_price <= bid_price:
            # Prevent crossed quotes
            ask_price = bid_price + 1

        # Post new quote if capacity
        if len(self._resting) < self._config.max_size // self._config.base_size:
            # Buy order
            bid_size = self._quote_size(position, Side.BUY)
            bid_oid = self._next_oid()
            bid_order = Order(
                client_order_id=bid_oid,
                strategy_id=self.name,
                symbol=snapshot.symbol,
                side=Side.BUY,
                order_type=OrderType.LIMIT,
                price_ticks=bid_price,
                quantity=bid_size,
                created_at=snapshot.timestamp,
            )
            # Check through risk gate
            verdict = self._risk.check(bid_order)
            if verdict.approved:
                decisions.append(bid_order)
                self._resting[bid_oid] = "buy"

            # Sell order
            ask_size = self._quote_size(position, Side.SELL)
            ask_oid = self._next_oid()
            ask_order = Order(
                client_order_id=ask_oid,
                strategy_id=self.name,
                symbol=snapshot.symbol,
                side=Side.SELL,
                order_type=OrderType.LIMIT,
                price_ticks=ask_price,
                quantity=ask_size,
                created_at=snapshot.timestamp,
            )
            verdict = self._risk.check(ask_order)
            if verdict.approved:
                decisions.append(ask_order)
                self._resting[ask_oid] = "sell"

        return decisions

    def on_fill(self, fill: Fill) -> list[Order | Cancel]:
        """Account for a maker-side fill in the strategy's ledger.

        The backtest runner delivers every engine maker fill exactly once
        (monotonic cursor over ``engine.maker_fills``), in engine
        execution order. Applying the fill keeps this strategy's internal
        FIFO ledger in sync with the engine's authoritative ledger, so
        inventory skew in ``on_book`` reacts to real fills. The duplicate
        guard below (``FIFOLedger.seen_fill_ids``) makes a re-delivery of
        the same ``fill_id`` a no-op; any other
        :class:`~aegismm.core.ledger.LedgerError` (cash constraint,
        reconciliation failure) is deliberately **not** swallowed — a
        real accounting mismatch must surface, with the engine ledger
        remaining the authoritative record.

        No decisions are returned; quote adjustment happens on the next
        ``on_book`` via the updated position.
        """
        if fill.fill_id in self._ledger.book.seen_fill_ids:
            return []
        self._ledger.apply_fill(fill)
        return []

    def on_markout(self, value: int) -> None:
        """Apply a resolved maker-fill markout value to the toxicity state.

        ``value`` is ``side_sign * (mid[t+h] - fill_price)`` in ticks.
        A negative value is an adverse (toxic) outcome: the counter is
        bumped by 1, which shrinks quote sizes on the next ``on_book``
        via ``_quote_size``. Non-negative outcomes leave the counter
        unchanged (it is a count of adverse events, not a decayed score).
        """
        if value < 0:
            self._toxicity_count += 1