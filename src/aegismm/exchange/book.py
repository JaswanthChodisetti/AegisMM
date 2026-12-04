"""Limit-order-book structure: price-time priority, FIFO per level.

Design notes (binding for the T1 engine — see docs/T1_NOTES.md):

* **Price-time priority.** At any price level, resting orders are filled
  in acceptance (time) order: the order that reached the level first is
  first in the FIFO queue. Implemented as a plain Python list per level
  preserving insertion order; no re-sorting ever happens, so time
  priority is exact and independent of hash ordering.
* **No crossed book.** The engine guarantees it never *rests* an order
  that would cross the opposite side's best price, and matching only ever
  executes at the resting order's price (no maker price improvement in
  T1).
* **Deterministic.** The book holds no wall-clock values, no sets whose
  iteration order matters, and no randomness. Its full state is
  reconstructible from the sequence of accepted orders, cancels and fills
  alone.
* Complexity (documented honestly — not a performance claim):
  * best bid / ask: O(levels) over one side's price keys
  * rest / cancel:   O(level size) for the queue remove
  * level query:    O(level size)
  Matching in :mod:`aegismm.exchange.engine` is O(levels consumed).
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field

from aegismm.core.types import BookSnapshot, Level, Order, Side

__all__ = ["OrderBook", "RestingOrder"]


@dataclass
class RestingOrder:
    """A live entry on one book level.

    ``order`` is the order's *current* lifecycle state; its
    ``filled_quantity`` is advanced as the maker fills (the wrapper is a
    plain dataclass so the engine can swap in a fresh order copy while
    preserving the entry's queue position). ``seq`` is the monotonic
    acceptance sequence (time priority); it is redundant for ordering
    (lists already preserve insertion order) but identifies an entry
    unambiguously in logs.
    """

    order: Order
    seq: int
    _queue_ref: list[RestingOrder] | None = field(default=None, repr=False, compare=False)

    @property
    def client_order_id(self) -> str:
        return self.order.client_order_id

    @property
    def remaining(self) -> int:
        return self.order.quantity - self.order.filled_quantity


class OrderBook:
    """Single-symbol limit order book.

    One book per symbol; the engine owns the symbol->book mapping. All
    prices are integer ticks; bids keyed by price hold the FIFO queue of
    resting buy orders, asks the same for sell orders.
    """

    def __init__(self, symbol: str) -> None:
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("symbol must be a non-empty string")
        self.symbol = symbol
        self._bids: dict[int, list[RestingOrder]] = {}
        self._asks: dict[int, list[RestingOrder]] = {}
        self._index: dict[str, RestingOrder] = {}
        self._seq = 0
        self.last_price: int | None = None
        self.volume: int = 0  # cumulative filled base-quantity across all fills

    # -- mutation --------------------------------------------------------------

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _pool(self, side: Side) -> dict[int, list[RestingOrder]]:
        return self._bids if side is Side.BUY else self._asks

    def rest(self, order: Order) -> RestingOrder:
        """Place a resting (maker) limit order on its level.

        The order must be a resting-capable LIMIT with remaining > 0.
        Returns the resting handle (also registered for cancel).
        """
        if order.price_ticks is None:
            raise ValueError("cannot rest a market order (price_ticks is None)")
        remaining = order.quantity - order.filled_quantity
        if remaining <= 0:
            raise ValueError("cannot rest a fully filled order")
        pool = self._pool(order.side)
        queue = pool.setdefault(order.price_ticks, [])
        entry = RestingOrder(order, self._next_seq(), queue)
        queue.append(entry)
        self._index[entry.client_order_id] = entry
        return entry

    def cancel(self, client_order_id: str) -> bool:
        """Remove a resting order from its level. True iff it was resting.

        The order object's lifecycle state is NOT changed here — the
        engine performs the legal transition; this only stops it matching.
        """
        entry = self._index.pop(client_order_id, None)
        if entry is None:
            return False
        queue = entry._queue_ref or self._pool(entry.order.side)[entry.order.price_ticks]
        with contextlib.suppress(ValueError):  # already removed
            queue.remove(entry)
        self._drop_if_empty(entry.order.side, entry.order.price_ticks)
        return True

    def complete(self, client_order_id: str) -> None:
        """Remove a now-fully-filled resting entry from the book.

        Call after advancing ``entry.order`` to a FILLED copy. Idempotent
        in the sense that a missing id is a no-op.
        """
        entry = self._index.pop(client_order_id, None)
        if entry is None:
            return
        queue = entry._queue_ref
        if queue is not None:
            with contextlib.suppress(ValueError):
                queue.remove(entry)
        self._drop_if_empty(entry.order.side, entry.order.price_ticks)

    def _drop_if_empty(self, side: Side, price: int) -> None:
        pool = self._pool(side)
        queue = pool.get(price)
        if queue is not None and not queue:
            del pool[price]

    # -- queries ----------------------------------------------------------------

    def best_price(self, side: Side) -> int | None:
        prices = [p for p, q in self._pool(side).items() if q]
        if not prices:
            return None
        return max(prices) if side is Side.BUY else min(prices)

    def level(self, side: Side, price: int | None) -> list[RestingOrder]:
        """Live FIFO queue at ``price`` (all levels if None, best first).

        The returned list is the book's live list: the engine may read it
        and advance entries in place, and call :meth:`complete` to drop
        filled ones. Do not mutate its order externally.
        """
        pool = self._pool(side)
        if price is None:
            out: list[RestingOrder] = []
            for price_key in sorted(pool, reverse=(side is Side.BUY)):
                out.extend(pool[price_key])
            return out
        return pool.get(price, [])

    def bid_levels(self) -> list[tuple[int, int]]:
        """(price, total remaining qty) per bid level, best (highest) first."""
        out = [(p, sum(r.remaining for r in q)) for p, q in self._bids.items()]
        return sorted(out, key=lambda t: t[0], reverse=True)

    def ask_levels(self) -> list[tuple[int, int]]:
        """(price, total remaining qty) per ask level, best (lowest) first."""
        out = [(p, sum(r.remaining for r in q)) for p, q in self._asks.items()]
        return sorted(out, key=lambda t: t[0])

    def snapshot(self, timestamp: int) -> BookSnapshot:
        """Aggregated-depth snapshot for this symbol."""
        bids = tuple(Level(p, q) for p, q in self.bid_levels())
        asks = tuple(Level(p, q) for p, q in self.ask_levels())
        return BookSnapshot(self.symbol, bids, asks, timestamp)
