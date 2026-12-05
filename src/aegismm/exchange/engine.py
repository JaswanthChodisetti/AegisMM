"""Deterministic limit-order-book exchange engine. (T1)

The engine is the concrete implementation of
:class:`aegismm.core.protocols.Exchange` for the simulator. Design
rules (binding — see docs/T1_NOTES.md):

* **Price-time priority.** Matching walks the opposite side level by
  level, best price first, FIFO within a level. Resting orders keep
  their queue position across partial fills.
* **All state changes route through**
  :mod:`aegismm.core.lifecycle` (:func:`transition`,
  :func:`apply_fill`); the engine never rewrites ``Order.state``
  directly.
* **Fees** are integer, computed from notional at configured basis-point
  rates, charged to the participant ledgers at execution. Rebates
  (negative rates) are accrued as exchange liabilities, never passed to
  ledgers (``Fill.fee`` is non-negative by construction).
* **Self-trade prevention.** A resting order of the aggressor's own
  ``strategy_id`` at a fillable price is *cancelled by the engine*
  (reason ``stp_self_trade``) — never skipped in place, which would
  leave a crossed book when an unfilled limit remainder rests.
* **Maker cash.** A resting BUY that cannot pay its side at execution
  time is cancelled (reason ``insufficient_maker_cash``); resting SELLs
  never fail the cash check. This also prevents a crossed book.
* **Time-in-force.** GTC limits rest their unfilled remainder; IOC
  (and all MARKET orders) cancel it; FOK is pre-checked and either fills
  in full or is rejected with no fills. MARKET orders can never rest.
* **Clock.** One integer tick per top-level event
  (``submit_order`` / ``cancel``). Fills inherit the tick of the event
  that produced them. No wall clock, no randomness anywhere in the
  engine: identical decision streams yield byte-identical event logs and
  state hashes across ``PYTHONHASHSEED``.
* **Conservation.** Each participant holds a
  :class:`aegismm.core.ledger.FIFOLedger`; every fill is applied to both
  the taker's and the maker's ledger. Invariant across any session:
  ``sum(ledger.cash) == sum(starting cash) - fees_collected`` and
  ``sum(ledger.position(sym).net) == 0`` for every symbol.

Complexity notes are documented honestly in
:mod:`aegismm.exchange.book`; this is not a performance claim.
"""

from __future__ import annotations

from dataclasses import asdict

from aegismm.core.ledger import FIFOLedger
from aegismm.core.lifecycle import apply_fill, transition
from aegismm.core.types import (
    BookSnapshot,
    Fill,
    MarketState,
    Order,
    OrderState,
    OrderType,
    Side,
    TimeInForce,
    Trade,
)
from aegismm.exchange.book import OrderBook, RestingOrder
from aegismm.exchange.event_log import EventLog
from aegismm.exchange.event_log import state_hash as _state_hash
from aegismm.exchange.fees import FeeConfig, compute_fee

__all__ = ["EngineError", "ExchangeEngine"]

_BPS = 10_000


class EngineError(Exception):
    """Raised for engine configuration or internal-consistency errors."""


def _max_payable(cash: int, side: Side, price: int, chunk: int, rate_bps: int) -> int:
    """Largest q <= ``chunk`` affordable at ``price`` under ``cash``.

    ``rate_bps`` must be the *charged* (non-negative) rate. SELLs are
    never cash-constrained (proceeds >= fees for rate <= 100%), so they
    return ``chunk`` unchanged.
    """
    if side is not Side.BUY:
        return chunk
    if price == 0:
        return chunk
    if rate_bps >= 0:
        # Requires q*price + (q*price*rate)//BPS <= cash. The floor in the
        # fee means the bound below is sufficient (never over-permissive).
        return min(chunk, (cash * _BPS) // (price * (_BPS + rate_bps)))
    return min(chunk, cash // price)


class ExchangeEngine:
    """Single-session deterministic LOB exchange.

    Implements the :class:`aegismm.core.protocols.Exchange` protocol
    (``submit_order``, ``cancel``, ``book_snapshot``, ``market_state``)
    and adds T1-internal observability (event log, state hash,
    per-participant ledgers, fee/rebate accounting).
    """

    def __init__(
        self,
        symbol: str = "BTC-USD",
        *,
        default_starting_cash_ticks: int = 0,
        fees: FeeConfig | None = None,
    ) -> None:
        if default_starting_cash_ticks < 0:
            raise EngineError("default starting cash must be non-negative")
        self.symbol = symbol
        self._fees = fees if fees is not None else FeeConfig()
        self._default_cash = default_starting_cash_ticks
        self._books: dict[str, OrderBook] = {symbol: OrderBook(symbol)}
        self._ledgers: dict[str, FIFOLedger] = {}
        self._starting_cash: dict[str, int] = {}
        self._rebates: dict[str, int] = {}
        self._fees_collected = 0
        self._clock = 0
        self._fill_seq = 0
        self._orders: dict[str, Order] = {}
        self._fills: list[Fill] = []        # taker-side fills (public record)
        self._maker_fills: list[Fill] = []  # maker-side fills (read-only, not in state_view)
        self._trades: list[Trade] = []
        self.log = EventLog()

    # -- participants / ledgers ------------------------------------------------

    def register_participant(
        self, strategy_id: str, starting_cash_ticks: int | None = None
    ) -> FIFOLedger:
        """Register a participant with a starting cash balance.

        Raises :class:`EngineError` if the participant already exists
        (with a different balance) — re-registering is not idempotent by
        design so silent double-seeding is impossible.
        """
        if strategy_id in self._ledgers:
            raise EngineError(f"participant {strategy_id!r} already registered")
        cash = self._default_cash if starting_cash_ticks is None else starting_cash_ticks
        if cash < 0:
            raise EngineError("starting cash must be non-negative")
        self._ledgers[strategy_id] = FIFOLedger(starting_cash_ticks=cash)
        self._starting_cash[strategy_id] = cash
        self._rebates.setdefault(strategy_id, 0)
        return self._ledgers[strategy_id]

    def ledger(self, strategy_id: str) -> FIFOLedger:
        """The participant's ledger, auto-registered with the default cash
        if this is their first touch of the session."""
        if strategy_id not in self._ledgers:
            self.register_participant(strategy_id)
        return self._ledgers[strategy_id]

    # -- Exchange protocol -------------------------------------------------------

    def submit_order(self, order: Order) -> None:
        """Submit an order for execution (protocol entry point).

        Outcomes are observable via :attr:`log`, :attr:`orders`,
        :attr:`fills` and :attr:`trades` — the protocol returns nothing.
        """
        self._clock += 1
        ts = self._clock
        self._log("order", {"order": asdict(order), "timestamp": ts}, before=True)
        self._process(order, ts)

    def cancel(self, client_order_id: str) -> bool:
        """Cancel a resting order. True iff it was resting and removed."""
        self._clock += 1
        ts = self._clock
        self._log(
            "cancel",
            {"client_order_id": client_order_id, "timestamp": ts},
            before=True,
        )
        order = self._orders.get(client_order_id)
        if order is None or order.state not in (OrderState.ACTIVE, OrderState.PARTIAL):
            return False
        book = self._books[order.symbol]
        if not book.cancel(client_order_id):
            return False
        cancelled = transition(order, OrderState.CANCELED)
        self._orders[client_order_id] = cancelled
        self._log(
            "cancelled",
            {"client_order_id": client_order_id, "reason": "user_cancel", "timestamp": ts},
            before=False,
        )
        return True

    def book_snapshot(self, symbol: str) -> BookSnapshot:
        return self._book(symbol).snapshot(self._clock)

    def market_state(self, symbol: str) -> MarketState:
        book = self._book(symbol)
        bid = book.best_price(Side.BUY)
        ask = book.best_price(Side.SELL)
        last = book.last_price or 0
        if bid is not None and ask is not None:
            mid = (bid + ask) // 2
            spread = max(0, ask - bid)
        else:
            mid = last
            spread = 0
        return MarketState(symbol, last, mid, spread, book.volume, self._clock)

    # -- observability -----------------------------------------------------------

    @property
    def clock(self) -> int:
        return self._clock

    @property
    def orders(self) -> dict[str, Order]:
        """client_order_id -> current order (latest lifecycle state)."""
        return dict(self._orders)

    @property
    def fills(self) -> tuple[Fill, ...]:
        """Taker-side fill records, in execution order."""
        return tuple(self._fills)

    @property
    def trades(self) -> tuple[Trade, ...]:
        """Tape events, in execution order."""
        return tuple(self._trades)

    @property
    def maker_fills(self) -> tuple[Fill, ...]:
        """Maker-side fill records, in execution order. Read-only; not in state_view."""
        return tuple(self._maker_fills)

    @property
    def fees_collected(self) -> int:
        """Non-negative fees charged to participant ledgers this session."""
        return self._fees_collected

    def rebates_owed(self, strategy_id: str) -> int:
        """Exchange liability (rebates) accrued to one participant."""
        return self._rebates.get(strategy_id, 0)

    def state_view(self) -> dict:
        """Normalised, hash-stable view of the full engine state."""
        ledgers: dict[str, dict] = {}
        for sid in sorted(self._ledgers):
            led = self._ledgers[sid]
            ledgers[sid] = {
                "cash": led.cash,
                "positions": {s: led.book.positions[s].net for s in sorted(led.book.positions)},
                "realized_pnl": led.realized_pnl,
                "fees": led.total_fees,
            }
        books: dict[str, dict] = {}
        for sym in sorted(self._books):
            book = self._books[sym]
            books[sym] = {
                "bids": [[p, q] for p, q in book.bid_levels()],
                "asks": [[p, q] for p, q in book.ask_levels()],
                "last_price": book.last_price,
                "volume": book.volume,
            }
        return {
            "clock": self._clock,
            "fill_seq": self._fill_seq,
            "fees_collected": self._fees_collected,
            "rebates": {k: self._rebates[k] for k in sorted(self._rebates)},
            "ledgers": ledgers,
            "books": books,
        }

    def state_hash(self) -> str:
        """SHA-256 over the canonical JSON of :meth:`state_view`."""
        return _state_hash(self.state_view())

    # -- internals ---------------------------------------------------------------

    def _book(self, symbol: str) -> OrderBook:
        return self._books.setdefault(symbol, OrderBook(symbol))

    def _log(self, event: str, payload: dict, before: bool) -> None:
        """Append one event. ``before=True`` hashes the state prior to the
        event being applied (input events); ``before=False`` hashes the
        state after (derived events). See event_log module docstring."""
        self.log.append({**payload, "event": event}, self.state_view())

    def _process(self, order: Order, ts: int) -> None:
        if order.state is not OrderState.NEW:
            self._log(
                "rejected",
                {
                    "client_order_id": order.client_order_id,
                    "reason": "order_state_not_new",
                    "timestamp": ts,
                },
                before=False,
            )
            return
        if order.client_order_id in self._orders:
            rejected = transition(order, OrderState.REJECTED)
            self._orders[order.client_order_id] = rejected
            self._log(
                "rejected",
                {
                    "client_order_id": order.client_order_id,
                    "reason": "duplicate_client_order_id",
                    "timestamp": ts,
                },
                before=False,
            )
            return

        self._orders[order.client_order_id] = order
        self.ledger(order.strategy_id)  # auto-register
        book = self._book(order.symbol)
        opposite = Side.SELL if order.side is Side.BUY else Side.BUY
        tif = self._effective_tif(order)

        if not self._is_aggressive(book, order, opposite):
            active = transition(order, OrderState.ACTIVE)
            book.rest(active)
            self._orders[order.client_order_id] = active
            self._log(
                "rested",
                {
                    "client_order_id": order.client_order_id,
                    "filled_quantity": 0,
                    "timestamp": ts,
                },
                before=False,
            )
            return

        if tif is TimeInForce.FOK:
            remaining, _cur = self._sweep(book, order, opposite, ts, execute=False)
            if remaining > 0:
                rejected = transition(order, OrderState.REJECTED)
                self._orders[order.client_order_id] = rejected
                self._log(
                    "rejected",
                    {
                        "client_order_id": order.client_order_id,
                        "reason": "fok_not_fillable",
                        "timestamp": ts,
                    },
                    before=False,
                )
                return

        cur = transition(order, OrderState.ACTIVE)
        self._orders[order.client_order_id] = cur
        remaining, cur = self._sweep(book, cur, opposite, ts, execute=True)

        if remaining == 0:
            self._orders[order.client_order_id] = cur
            self._log(
                "filled",
                {"client_order_id": order.client_order_id, "timestamp": ts},
                before=False,
            )
            return

        if tif is TimeInForce.IOC:
            cancelled = transition(cur, OrderState.CANCELED)
            self._orders[order.client_order_id] = cancelled
            self._log(
                "cancelled_remainder",
                {
                    "client_order_id": order.client_order_id,
                    "reason": "ioc_remainder",
                    "filled_quantity": order.quantity - remaining,
                    "timestamp": ts,
                },
                before=False,
            )
            return

        # GTC limit: rest the remainder (never a market order — see
        # _effective_tif). The sweep guarantees no opposite liquidity
        # remains at a crossing price, so resting cannot cross the book.
        book.rest(cur)
        self._orders[order.client_order_id] = cur
        self._log(
            "rested",
            {
                "client_order_id": order.client_order_id,
                "filled_quantity": order.quantity - remaining,
                "timestamp": ts,
            },
            before=False,
        )

    def _effective_tif(self, order: Order) -> TimeInForce:
        """None -> GTC for limits, IOC for markets. Markets can never
        rest: explicit GTC on a market order is treated as IOC, FOK is
        honoured as FOK."""
        tif = order.time_in_force
        if order.order_type is OrderType.MARKET:
            return TimeInForce.FOK if tif is TimeInForce.FOK else TimeInForce.IOC
        return TimeInForce.GTC if tif is None else tif

    def _is_aggressive(self, book: OrderBook, order: Order, opposite: Side) -> bool:
        best = book.best_price(opposite)
        if order.order_type is OrderType.MARKET:
            return True
        if best is None:
            return False
        if order.side is Side.BUY:
            return order.price_ticks is not None and order.price_ticks >= best
        return order.price_ticks is not None and order.price_ticks <= best

    def _sweep(
        self,
        book: OrderBook,
        cur: Order,
        opposite: Side,
        ts: int,
        execute: bool,
    ) -> tuple[int, Order]:
        """Match ``cur`` against the ``opposite`` side.

        Returns ``(remaining, updated_cur)``. With ``execute=False`` the
        book and ledgers are untouched (taker cash is simulated in
        place); the remaining quantity is what FOK pre-checks against.
        """
        remaining = cur.quantity - cur.filled_quantity
        cash_t = self._ledgers[cur.strategy_id].cash
        limit = cur.price_ticks if cur.order_type is OrderType.LIMIT else None
        taker_rate = max(0, self._fees.taker_rate_bps)
        maker_rate = max(0, self._fees.maker_rate_bps)

        for entry in book.level(opposite, None):
            if remaining == 0:
                break
            price = entry.order.price_ticks
            if limit is not None:
                if cur.side is Side.BUY and price > limit:
                    break
                if cur.side is Side.SELL and price < limit:
                    break
            if entry.remaining == 0:
                continue
            if entry.order.strategy_id == cur.strategy_id:
                # Self-trade: cancel the blocking own order rather than
                # leaving it to cross the book (see module docstring).
                if execute:
                    self._cancel_entry(entry, "stp_self_trade", ts)
                continue

            chunk = min(remaining, entry.remaining)
            t_payable = _max_payable(cash_t, cur.side, price, chunk, taker_rate)
            if t_payable == 0:
                break
            chunk = t_payable
            if opposite is Side.BUY:
                m_cash = self._ledgers[entry.order.strategy_id].cash
                m_payable = _max_payable(m_cash, Side.BUY, price, chunk, maker_rate)
                if m_payable == 0:
                    if execute:
                        self._cancel_entry(entry, "insufficient_maker_cash", ts)
                    continue
                chunk = m_payable

            if execute:
                self._execute_fill(cur, entry, chunk, ts)
                cash_t = self._ledgers[cur.strategy_id].cash
                remaining -= chunk
                cur = apply_fill(cur, chunk)
            else:
                remaining -= chunk
                if cur.side is Side.BUY:
                    charge = max(price * chunk + compute_fee(price * chunk, taker_rate), 0)
                    cash_t -= charge
        return remaining, cur

    def _execute_fill(self, taker: Order, entry: RestingOrder, qty: int, ts: int) -> None:
        book = self._books[taker.symbol]
        maker = entry.order
        price = maker.price_ticks
        notional = price * qty
        taker_fee = compute_fee(notional, self._fees.taker_rate_bps)
        maker_fee = compute_fee(notional, self._fees.maker_rate_bps)
        self._fill_seq += 1
        seq = self._fill_seq

        taker_fill = Fill(
            f"f{seq}", taker.client_order_id, taker.symbol, taker.side, price, qty,
            max(0, taker_fee), ts,
        )
        maker_fill = Fill(
            f"m{seq}", maker.client_order_id, taker.symbol, maker.side, price, qty,
            max(0, maker_fee), ts,
        )
        self._log(
            "fill",
            {
                "fill": asdict(taker_fill),
                "maker_client_order_id": maker.client_order_id,
                "timestamp": ts,
            },
            before=True,
        )
        self._ledgers[taker.strategy_id].apply_fill(taker_fill)
        self._ledgers[maker.strategy_id].apply_fill(maker_fill)
        if taker_fee < 0:
            self._rebates[taker.strategy_id] = self._rebates.get(taker.strategy_id, 0) - taker_fee
        elif taker_fee > 0:
            self._fees_collected += taker_fee
        if maker_fee < 0:
            self._rebates[maker.strategy_id] = self._rebates.get(maker.strategy_id, 0) - maker_fee
        elif maker_fee > 0:
            self._fees_collected += maker_fee

        new_maker = apply_fill(maker, qty)
        entry.order = new_maker
        self._orders[maker.client_order_id] = new_maker
        if new_maker.state is OrderState.FILLED:
            book.complete(maker.client_order_id)

        book.last_price = price
        book.volume += qty
        self._fills.append(taker_fill)
        self._maker_fills.append(maker_fill)
        self._trades.append(Trade(f"t{seq}", taker.symbol, taker.side, price, qty, ts))

    def _cancel_entry(self, entry: RestingOrder, reason: str, ts: int) -> None:
        book = self._books[entry.order.symbol]
        cancelled = transition(entry.order, OrderState.CANCELED)
        book.cancel(entry.client_order_id)
        self._orders[entry.client_order_id] = cancelled
        self._log(
            "cancelled",
            {
                "client_order_id": entry.client_order_id,
                "reason": reason,
                "timestamp": ts,
            },
            before=False,
        )
