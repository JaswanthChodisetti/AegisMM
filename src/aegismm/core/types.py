"""Core exchange-facing value types for AegisMM.

Conventions (binding for every module):

* Prices are integers in **ticks** — the exchange's smallest price
  increment. No floating point ever crosses a module boundary.
* Quantities are integers in the base-asset's base unit.
* Timestamps are integers on a deterministic exchange clock (tick index
  or integer milliseconds). Wall-clock values must never appear on
  exchange-facing data.
* Fees are integers in the exchange's fee currency (quote ticks by
  default).
* Every structure in this module is a frozen dataclass: immutable after
  construction, hashable, safe to share between the strategy, risk and
  ledger layers.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "Side",
    "OrderType",
    "OrderState",
    "TimeInForce",
    "Order",
    "Fill",
    "Quote",
    "Trade",
    "Level",
    "BookSnapshot",
    "MarketState",
    "RiskVerdict",
    "Cancel",
]


class Side(StrEnum):
    """Aggressor side of an order or fill."""

    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    """Order types accepted on the exchange.

    MARKET orders carry ``price_ticks=None``; LIMIT orders require a
    non-negative integer price.
    """

    LIMIT = "limit"
    MARKET = "market"


class OrderState(StrEnum):
    """Explicit order lifecycle states.

    NEW -> ACTIVE -> PARTIAL -> FILLED | CANCELED | REJECTED.
    See :mod:`aegismm.core.lifecycle` for the transition rules.
    """

    NEW = "new"
    ACTIVE = "active"
    PARTIAL = "partial"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"


class TimeInForce(StrEnum):
    """Time-in-force for resting orders.

    Added in T1 (backward-compatible optional field on :class:`Order`).
    ``None`` (the default) means: GTC for LIMIT orders, IOC semantics for
    MARKET orders (an aggressive market order never rests). See
    docs/T1_NOTES.md, section 7.

    * ``GTC``: rest until fully filled, explicitly canceled, or rejected.
    * ``IOC``: execute what can execute immediately, cancel the rest.
    * ``FOK``: either execute the full quantity immediately or reject.
    """

    GTC = "gtc"
    IOC = "ioc"
    FOK = "fok"


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _require_str(value: object, name: str) -> None:
    if not isinstance(value, str) or value == "":
        raise ValueError(f"{name} must be a non-empty string, got {value!r}")


def _require_int(value: object, name: str) -> None:
    # bool is a subclass of int; reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")


def _require_pos_int(value: object, name: str) -> None:
    _require_int(value, name)
    assert isinstance(value, int)
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value}")


def _require_nonneg_int(value: object, name: str) -> None:
    _require_int(value, name)
    assert isinstance(value, int)
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value}")


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Order:
    """A strategy's order intent, as it travels through the risk layer
    toward the exchange.

    ``state`` and ``filled_quantity`` are mutable-by-copy: every lifecycle
    change produces a new ``Order`` (see :mod:`aegismm.core.lifecycle`).
    """

    client_order_id: str
    strategy_id: str
    symbol: str
    side: Side
    order_type: OrderType
    price_ticks: int | None
    quantity: int
    created_at: int
    state: OrderState = OrderState.NEW
    filled_quantity: int = 0
    time_in_force: TimeInForce | None = None

    def __post_init__(self) -> None:
        _require_str(self.client_order_id, "client_order_id")
        _require_str(self.strategy_id, "strategy_id")
        _require_str(self.symbol, "symbol")
        if not isinstance(self.side, Side):
            raise TypeError(f"side must be a Side, got {type(self.side).__name__}")
        if not isinstance(self.order_type, OrderType):
            raise TypeError(
                f"order_type must be an OrderType, got {type(self.order_type).__name__}"
            )
        _require_pos_int(self.quantity, "quantity")
        _require_nonneg_int(self.created_at, "created_at")
        if not isinstance(self.state, OrderState):
            raise TypeError(
                f"state must be an OrderState, got {type(self.state).__name__}"
            )
        _require_int(self.filled_quantity, "filled_quantity")
        if not 0 <= self.filled_quantity <= self.quantity:
            raise ValueError(
                f"filled_quantity must be in [0, quantity], "
                f"got {self.filled_quantity} for quantity {self.quantity}"
            )
        if self.time_in_force is not None and not isinstance(self.time_in_force, TimeInForce):
            raise TypeError(
                "time_in_force must be a TimeInForce or None, "
                f"got {type(self.time_in_force).__name__}"
            )
        if self.order_type is OrderType.LIMIT:
            _require_nonneg_int(self.price_ticks, "price_ticks")
        elif self.price_ticks is not None:
            raise ValueError("MARKET orders must have price_ticks=None")


@dataclass(frozen=True)
class Fill:
    """An exchange execution report for one fill of a limit/market order."""

    fill_id: str
    client_order_id: str
    symbol: str
    side: Side
    price_ticks: int
    quantity: int
    fee: int
    timestamp: int

    def __post_init__(self) -> None:
        _require_str(self.fill_id, "fill_id")
        _require_str(self.client_order_id, "client_order_id")
        _require_str(self.symbol, "symbol")
        if not isinstance(self.side, Side):
            raise TypeError(f"side must be a Side, got {type(self.side).__name__}")
        _require_nonneg_int(self.price_ticks, "price_ticks")
        _require_pos_int(self.quantity, "quantity")
        _require_nonneg_int(self.fee, "fee")
        _require_nonneg_int(self.timestamp, "timestamp")


@dataclass(frozen=True)
class Quote:
    """Top-of-book snapshot: best bid/ask with sizes."""

    symbol: str
    bid_price_ticks: int
    ask_price_ticks: int
    bid_quantity: int
    ask_quantity: int
    timestamp: int

    def __post_init__(self) -> None:
        _require_str(self.symbol, "symbol")
        _require_nonneg_int(self.bid_price_ticks, "bid_price_ticks")
        _require_nonneg_int(self.ask_price_ticks, "ask_price_ticks")
        _require_pos_int(self.bid_quantity, "bid_quantity")
        _require_pos_int(self.ask_quantity, "ask_quantity")
        _require_nonneg_int(self.timestamp, "timestamp")
        if self.bid_price_ticks > self.ask_price_ticks:
            raise ValueError(
                "quote is crossed: "
                f"bid {self.bid_price_ticks} > ask {self.ask_price_ticks}"
            )


@dataclass(frozen=True)
class Trade:
    """A tape event: one executable trade at one price."""

    trade_id: str
    symbol: str
    side: Side
    price_ticks: int
    quantity: int
    timestamp: int

    def __post_init__(self) -> None:
        _require_str(self.trade_id, "trade_id")
        _require_str(self.symbol, "symbol")
        if not isinstance(self.side, Side):
            raise TypeError(f"side must be a Side, got {type(self.side).__name__}")
        _require_nonneg_int(self.price_ticks, "price_ticks")
        _require_pos_int(self.quantity, "quantity")
        _require_nonneg_int(self.timestamp, "timestamp")


@dataclass(frozen=True)
class Level:
    """One depth level of the order book."""

    price_ticks: int
    quantity: int

    def __post_init__(self) -> None:
        _require_nonneg_int(self.price_ticks, "price_ticks")
        _require_pos_int(self.quantity, "quantity")


@dataclass(frozen=True)
class BookSnapshot:
    """Full depth snapshot of the book for one symbol.

    ``bids`` is sorted by price descending (best first), ``asks`` by
    price ascending (best first). Prices within one side are strictly
    monotonic (aggregated levels), and a two-sided book must not be
    crossed.
    """

    symbol: str
    bids: tuple[Level, ...]
    asks: tuple[Level, ...]
    timestamp: int

    def __post_init__(self) -> None:
        _require_str(self.symbol, "symbol")
        _require_nonneg_int(self.timestamp, "timestamp")
        if not isinstance(self.bids, tuple) or not isinstance(self.asks, tuple):
            raise TypeError("bids and asks must be tuples of Level")
        for name, levels, descending in (
            ("bids", self.bids, True),
            ("asks", self.asks, False),
        ):
            for lvl in levels:
                if not isinstance(lvl, Level):
                    raise TypeError(f"{name} entries must be Level")
            prices = [lvl.price_ticks for lvl in levels]
            for a, b in zip(prices, prices[1:], strict=False):
                if descending:
                    if a <= b:
                        raise ValueError(
                            "bids must be strictly decreasing by price (best first)"
                        )
                elif a >= b:
                    raise ValueError(
                        "asks must be strictly increasing by price (best first)"
                    )
        if self.bids and self.asks and self.bids[0].price_ticks > self.asks[0].price_ticks:
            raise ValueError("book is crossed: best bid > best ask")


@dataclass(frozen=True)
class MarketState:
    """Derived market state handed to the risk layer alongside an order."""

    symbol: str
    last_price_ticks: int
    mid_price_ticks: int
    spread_ticks: int
    volume: int
    timestamp: int

    def __post_init__(self) -> None:
        _require_str(self.symbol, "symbol")
        _require_nonneg_int(self.last_price_ticks, "last_price_ticks")
        _require_nonneg_int(self.mid_price_ticks, "mid_price_ticks")
        _require_nonneg_int(self.spread_ticks, "spread_ticks")
        _require_nonneg_int(self.volume, "volume")
        _require_nonneg_int(self.timestamp, "timestamp")


@dataclass(frozen=True)
class RiskVerdict:
    """Outcome of a risk check for one order.

    A rejected order (``approved=False``) must carry a non-empty
    ``reason`` for the log; an approved one carries ``"approved"`` or
    similar.
    """

    client_order_id: str
    approved: bool
    reason: str
    decision_at: int

    def __post_init__(self) -> None:
        _require_str(self.client_order_id, "client_order_id")
        if not isinstance(self.approved, bool):
            raise TypeError(
                f"approved must be a bool, got {type(self.approved).__name__}"
            )
        _require_str(self.reason, "reason")
        _require_nonneg_int(self.decision_at, "decision_at")


@dataclass(frozen=True)
class Cancel:
    """A strategy's intent to cancel a resting order.

    Companion to :class:`Order` in strategy decisions; documented
    extension of the T0 type set — cancelling requires only the
    client order id.
    """

    client_order_id: str
    strategy_id: str
    reason: str
    timestamp: int

    def __post_init__(self) -> None:
        _require_str(self.client_order_id, "client_order_id")
        _require_str(self.strategy_id, "strategy_id")
        _require_str(self.reason, "reason")
        _require_nonneg_int(self.timestamp, "timestamp")
