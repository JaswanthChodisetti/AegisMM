"""Stable, minimal protocols for the AegisMM layer boundaries.

Architecture rules enforced by this module (and the test suite):

* A :class:`Strategy` consumes :class:`~aegismm.core.types.BookSnapshot`
  and :class:`~aegismm.core.types.Fill` objects and emits
  :class:`~aegismm.core.types.Order` / :class:`~aegismm.core.types.Cancel`
  decisions. It never touches exchange internals.
* :class:`RiskCheck` sits between the strategy and execution: every
  order must carry a :class:`~aegismm.core.types.RiskVerdict` before it
  may reach the :class:`Exchange`.
* :class:`Exchange` is a pure interface. The concrete exchange simulator
  (T1) is the only implementation; it is kept fully independent of the
  tournament adapter.
* :class:`TournamentAdapter` is intentionally minimal and
  environment-neutral: **no external tournament protocol is assumed**.
  A concrete adapter is not implemented in T0 and must not be invented
  speculatively — it is built only against the tournament
  documentation when that work starts.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from aegismm.core.types import (
    BookSnapshot,
    Cancel,
    Fill,
    MarketState,
    Order,
    RiskVerdict,
)

__all__ = ["Strategy", "Exchange", "RiskCheck", "TournamentAdapter"]


@runtime_checkable
class Strategy(Protocol):
    """Decision-making layer.

    Implementations receive market data and execution feedback and emit
    order/cancel decisions. They never hold a reference to an exchange
    or its internals; all their output passes through the risk layer.
    """

    name: str

    def on_book(self, snapshot: BookSnapshot) -> Sequence[Order | Cancel]:
        """Produce decisions from a fresh book snapshot."""
        ...

    def on_fill(self, fill: Fill) -> Sequence[Order | Cancel]:
        """Produce decisions from one execution report."""
        ...


@runtime_checkable
class Exchange(Protocol):
    """Execution interface.

    The concrete simulator (T1) is the only implementation in the
    system; it must be independent of the tournament adapter. All
    submitted orders are those that passed the risk layer.
    """

    def submit_order(self, order: Order) -> None:
        """Submit a risk-approved order for execution."""
        ...

    def cancel(self, client_order_id: str) -> bool:
        """Cancel a resting order. True if it was resting, False if not
        found (already filled/canceled/rejected)."""
        ...

    def book_snapshot(self, symbol: str) -> BookSnapshot:
        """Current full-depth book for one symbol."""
        ...

    def market_state(self, symbol: str) -> MarketState:
        """Current derived market state for one symbol."""
        ...


@runtime_checkable
class RiskCheck(Protocol):
    """Risk validation layer, sitting between strategy and execution.

    Every order emitted by a strategy must be evaluated here before it
    may reach the exchange. A :class:`RiskVerdict` with
    ``approved=False`` blocks the order.
    """

    def check(self, order: Order, market: MarketState) -> RiskVerdict:
        """Evaluate one order against the risk limits and market state."""
        ...


@runtime_checkable
class TournamentAdapter(Protocol):
    """Minimal environment-neutral bridge to an external tournament.

    Deliberately contains **no** external protocol assumptions: the
    concrete adapter will be written against the tournament's actual
    documentation when that milestone starts, mapping that environment's
    specifics onto the core types. Keeping the interface this small is a
    documented T0 decision — see AI_LOG.md.
    """

    def start(self) -> None:
        """Begin a tournament session."""
        ...

    def stop(self) -> None:
        """End the session cleanly."""
        ...

    def next_market_data(self) -> BookSnapshot | None:
        """Return the next market-data event, or None when the feed is
        exhausted."""
        ...

    def place_orders(self, orders: Sequence[Order]) -> None:
        """Submit risk-approved orders into the tournament environment."""
        ...
