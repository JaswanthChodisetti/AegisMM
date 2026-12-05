"""Fixed-spread baseline market-making strategy.

Simple market maker with symmetric quotes around the mid price.
Used as a baseline for comparison with adaptive strategies.

Design rules:
- Integer tick prices only
- Positive integer quantities
- Never crosses bid/ask
- Quotes at fixed spread around mid
"""

from __future__ import annotations

from dataclasses import dataclass

from aegismm.core.types import (
    BookSnapshot,
    Cancel,
    Fill,
    Order,
    OrderType,
    Side,
)

__all__ = ["FixedConfig", "FixedSpreadStrategy"]


@dataclass(frozen=True)
class FixedConfig:
    """Configuration for fixed-spread market maker."""

    quote_size: int = 10  # Base quantity per level
    spread_ticks: int = 20  # Half-spread around mid
    depth_levels: int = 3  # Number of levels per side
    cancel_rate_bps: int = 1000  # Probability of cancel/rebalance per tick


def _compute_market_state(snapshot: BookSnapshot) -> tuple[int, int, int]:
    """Compute mid price and spread from a book snapshot.

    Returns (mid, spread, valid) where valid is True if the book is not crossed.
    """
    if not snapshot.bids or not snapshot.asks:
        return 0, 0, False

    best_bid = snapshot.bids[0].price_ticks
    best_ask = snapshot.asks[0].price_ticks

    if best_bid > best_ask:  # Crossed book
        return 0, 0, False

    mid = (best_bid + best_ask) // 2
    spread = best_ask - best_bid
    return mid, spread, True


class FixedSpreadStrategy:
    """Baseline market-making strategy with symmetric fixed quotes.

    This strategy provides a simple reference implementation:
    - Posts limit orders at mid ± spreadTicks
    - Maintains symmetric depth on both sides
    - Rebalances periodically (cancel oldest, re-post)
    """

    name: str = "fixed_spread"

    def __init__(self, config: FixedConfig) -> None:
        self._config = config
        self._resting: dict[str, str] = {}  # client_order_id -> side
        self._seq = 0

    def _next_oid(self) -> str:
        oid = f"q{self._seq}"
        self._seq += 1
        return oid

    def on_book(self, snapshot: BookSnapshot) -> list[Order | Cancel]:
        """Produce decisions from a fresh book snapshot."""
        decisions: list[Order | Cancel] = []

        mid, spread, valid = _compute_market_state(snapshot)
        if not valid:
            return []

        # Cancel some resting orders (with probability from config)
        # For simplicity, cancel one random order if any exist
        # In production, this would use the tick count for probabilistic cancels
        if self._resting and self._config.cancel_rate_bps > 0:
            # Cancel the oldest
            oldest_coi = next(iter(self._resting))
            side = self._resting.pop(oldest_coi)
            decisions.append(Cancel(
                client_order_id=oldest_coi,
                strategy_id=self.name,
                reason="rebalance",
                timestamp=snapshot.timestamp,
            ))

        # Post new quote if we have capacity
        if len(decisions) < 2 and len(self._resting) < self._config.depth_levels * 2:
            for side in (Side.BUY, Side.SELL):
                if len(self._resting) >= self._config.depth_levels * 2:
                    break
                if side is Side.BUY:
                    price = mid - self._config.spread_ticks // 2
                else:
                    price = mid + self._config.spread_ticks // 2
                if price < 0:
                    continue
                oid = self._next_oid()
                order = Order(
                    client_order_id=oid,
                    strategy_id=self.name,
                    symbol=snapshot.symbol,
                    side=side,
                    order_type=OrderType.LIMIT,
                    price_ticks=price,
                    quantity=self._config.quote_size,
                    created_at=snapshot.timestamp,
                )
                decisions.append(order)
                self._resting[oid] = "buy" if side is Side.BUY else "sell"

        return decisions

    def on_fill(self, fill: Fill) -> list[Order | Cancel]:
        """Produce decisions from an execution report."""
        # For baseline, we don't adjust quotes on fills
        # In adaptive, this would update inventory exposure
        return []