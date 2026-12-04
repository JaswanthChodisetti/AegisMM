"""FIFO portfolio ledger for AegisMM.

This is the system of record for cash, inventory, fees and PnL. All
other layers read it; only it mutates position state.

Accounting conventions (binding, enforced by the invariants test
suite):

* **Integer arithmetic only.** Prices in ticks, quantities in base
  units, fees in fee units (quote ticks by default). No floats, no
  rounding.
* **Cash accounting.** Buying ``q`` units at ``p`` ticks with fee
  ``f`` costs ``q * p + f`` quote ticks of cash. Selling ``q`` at
  ``p`` with fee ``f`` earns ``q * p - f``. A buy that would drive
  cash negative is rejected with :class:`LedgerError` (the check
  applies to the *post-fee* balance; a sell can never take cash below
  zero by construction because gross proceeds are non-negative... the
  check is applied uniformly for simplicity and symmetry).
* **Inventory accounting.** Long positions are held as a **FIFO lot
  queue** — a sell consumes the oldest long lots first. Short
  positions are the mirror: buys consume the oldest short lots
  first. When a buyback exceeds the short position (or a sale
  exceeds the long position), the excess opens a new opposite lot.
* **Realized PnL.** Closing ``take`` units realizes
  ``(close - open) * take`` ticks for a long lot and
  ``(open - close) * take`` ticks for a short lot. Fees are
  accounted separately and are *never* part of PnL.
* **Unrealized PnL.** Measured against a caller-supplied mark price:
  longs ``sum((mark - open) * q)``; shorts ``sum((open - mark) * q)``.
* **Duplicate-fill protection.** Every
  :class:`~aegismm.core.types.Fill` is accounted exactly once;
  re-applying a fill with the same ``fill_id`` raises
  :class:`LedgerError`.
* **Reconciliation.** :meth:`FIFOLedger.reconcile` asserts the
  invariants (lot quantities positive; lots' implied net equals the
  recorded position net; flat positions hold no open lots) and
  :meth:`apply_fill` calls it after every execution before
  returning.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aegismm.core.types import Fill, Side

__all__ = [
    "LedgerError",
    "Position",
    "Lot",
    "PositionBook",
    "FIFOLedger",
]


class LedgerError(Exception):
    """Raised on ledger accounting or invariant violations."""


@dataclass
class Position:
    """Per-symbol position record.

    ``net`` is the signed base-asset quantity (positive = long,
    negative = short). ``average_cost_ticks`` is informational only —
    PnL is driven by FIFO lots, not average cost — and is ``None``
    while the position is flat.
    """

    net: int = 0
    average_cost_ticks: int | None = None

    @property
    def is_flat(self) -> bool:
        return self.net == 0


@dataclass
class Lot:
    """One open FIFO lot (long or short)."""

    price_ticks: int
    quantity: int
    side: Side
    opened_at: int


@dataclass
class PositionBook:
    """The full ledger state, exposed read-only through the ledger."""

    cash_ticks: int = 0
    positions: dict[str, Position] = field(default_factory=dict)
    long_lots: dict[str, list[Lot]] = field(default_factory=dict)
    short_lots: dict[str, list[Lot]] = field(default_factory=dict)
    seen_fill_ids: set[str] = field(default_factory=set, compare=False)
    realized_pnl_ticks: int = 0
    total_fees: int = 0
    fill_count: int = 0


class FIFOLedger:
    """FIFO cash, inventory and PnL ledger.

    Public surface:

    * :meth:`apply_fill` — the only mutation entry point; accounts for
      one fill, enforces duplicate protection and runs post-execution
      reconciliation.
    * :meth:`unrealized_pnl` / :meth:`total_unrealized_pnl` —
      mark-to-value PnL.
    * :meth:`reconcile` — invariant assertion.
    * :attr:`book` — the live :class:`PositionBook`.
    """

    def __init__(self, starting_cash_ticks: int = 0) -> None:
        if starting_cash_ticks < 0:
            raise LedgerError("starting cash cannot be negative")
        self._book = PositionBook(cash_ticks=starting_cash_ticks)
        self._starting_cash = starting_cash_ticks

    # -- accessors -----------------------------------------------------------

    @property
    def book(self) -> PositionBook:
        """Live ledger state (mutated only through :meth:`apply_fill`)."""
        return self._book

    def position(self, symbol: str) -> Position:
        """Current position for ``symbol`` (flat if unseen)."""
        return self._book.positions.setdefault(symbol, Position())

    @property
    def cash(self) -> int:
        """Current quote-currency cash balance in ticks."""
        return self._book.cash_ticks

    @property
    def realized_pnl(self) -> int:
        """Cumulative realized PnL in ticks (fees excluded)."""
        return self._book.realized_pnl_ticks

    @property
    def total_fees(self) -> int:
        """Cumulative fees paid, in fee units."""
        return self._book.total_fees

    # -- core operation --------------------------------------------------------

    def apply_fill(self, fill: Fill) -> None:
        """Account for one :class:`~aegismm.core.types.Fill`.

        Validates, enforces duplicate protection, updates cash and
        inventory (FIFO), records realized PnL, then runs
        :meth:`reconcile` before returning.

        Raises:
            LedgerError: duplicate fill, negative post-fill cash, or a
                reconciliation failure.
        """
        if fill.fill_id in self._book.seen_fill_ids:
            raise LedgerError(f"duplicate fill: {fill.fill_id!r}")
        self._book.seen_fill_ids.add(fill.fill_id)

        notional = fill.price_ticks * fill.quantity
        cash_delta = -notional if fill.side is Side.BUY else notional
        new_cash = self._book.cash_ticks + cash_delta - fill.fee
        if new_cash < 0:
            raise LedgerError(
                f"fill {fill.fill_id!r} would drive cash negative "
                f"({self._book.cash_ticks} -> {new_cash})"
            )
        self._book.cash_ticks = new_cash
        self._book.total_fees += fill.fee
        self._book.fill_count += 1

        pos = self.position(fill.symbol)
        signed_qty = fill.quantity if fill.side is Side.BUY else -fill.quantity
        pos.net += signed_qty

        self._update_lots(fill.symbol, fill, signed_qty)
        self._update_average_cost(fill.symbol)
        self.reconcile()

    # -- PnL -------------------------------------------------------------------

    def unrealized_pnl(self, symbol: str, mark_price_ticks: int) -> int:
        """Unrealized PnL for ``symbol`` against ``mark_price_ticks``.

        Long lots: ``(mark - open) * q``; short lots:
        ``(open - mark) * q``. Fees are not included.
        """
        if mark_price_ticks < 0:
            raise LedgerError("mark price must be non-negative")
        total = 0
        for lot in self._book.long_lots.get(symbol, []):
            total += (mark_price_ticks - lot.price_ticks) * lot.quantity
        for lot in self._book.short_lots.get(symbol, []):
            total += (lot.price_ticks - mark_price_ticks) * lot.quantity
        return total

    def total_unrealized_pnl(self, marks: dict[str, int]) -> int:
        """Sum of :meth:`unrealized_pnl` over the symbols in ``marks``."""
        return sum(self.unrealized_pnl(symbol, px) for symbol, px in marks.items())

    # -- internals ---------------------------------------------------------------

    def _update_lots(self, symbol: str, fill: Fill, signed_qty: int) -> None:
        if fill.side is Side.BUY:
            closed = self._consume_short_lots(symbol, fill, signed_qty)
            leftover = signed_qty - closed
            if leftover > 0:
                self._book.long_lots.setdefault(symbol, []).append(
                    Lot(fill.price_ticks, leftover, Side.BUY, fill.timestamp)
                )
        else:
            closed = self._consume_long_lots(symbol, fill, -signed_qty)
            leftover = -signed_qty - closed
            if leftover > 0:
                self._book.short_lots.setdefault(symbol, []).append(
                    Lot(fill.price_ticks, leftover, Side.SELL, fill.timestamp)
                )

    def _consume_long_lots(self, symbol: str, fill: Fill, sell_qty: int) -> int:
        """Consume the oldest long lots; return the quantity closed."""
        lots = self._book.long_lots.get(symbol, [])
        remaining = sell_qty
        closed = 0
        while remaining > 0 and lots:
            lot = lots[0]
            take = min(lot.quantity, remaining)
            self._book.realized_pnl_ticks += (fill.price_ticks - lot.price_ticks) * take
            lot.quantity -= take
            remaining -= take
            closed += take
            if lot.quantity == 0:
                lots.pop(0)
        return closed

    def _consume_short_lots(self, symbol: str, fill: Fill, buy_qty: int) -> int:
        """Consume the oldest short lots; return the quantity closed."""
        lots = self._book.short_lots.get(symbol, [])
        remaining = buy_qty
        closed = 0
        while remaining > 0 and lots:
            lot = lots[0]
            take = min(lot.quantity, remaining)
            self._book.realized_pnl_ticks += (lot.price_ticks - fill.price_ticks) * take
            lot.quantity -= take
            remaining -= take
            closed += take
            if lot.quantity == 0:
                lots.pop(0)
        return closed

    def _update_average_cost(self, symbol: str) -> None:
        pos = self.position(symbol)
        if pos.is_flat:
            pos.average_cost_ticks = None
            return
        open_lots = (
            self._book.long_lots.get(symbol, [])
            if pos.net > 0
            else self._book.short_lots.get(symbol, [])
        )
        qty = sum(lot.quantity for lot in open_lots)
        if qty == 0:
            pos.average_cost_ticks = None
        else:
            pos.average_cost_ticks = sum(
                lot.price_ticks * lot.quantity for lot in open_lots
            ) // qty

    # -- reconciliation ------------------------------------------------------------

    def reconcile(self) -> None:
        """Assert ledger invariants; call after every execution.

        Checks: lot quantities strictly positive; lots' implied net
        equals the recorded position net per symbol; flat positions
        hold no open lots.

        Raises:
            LedgerError: on any violation.
        """
        for symbol, pos in self._book.positions.items():
            long_qty = sum(lot.quantity for lot in self._book.long_lots.get(symbol, []))
            short_qty = sum(lot.quantity for lot in self._book.short_lots.get(symbol, []))
            if pos.net > 0:
                if long_qty != pos.net:
                    raise LedgerError(
                        f"reconciliation failed for {symbol!r}: "
                        f"long lots {long_qty} != net {pos.net}"
                    )
            elif pos.net < 0:
                if short_qty != -pos.net:
                    raise LedgerError(
                        f"reconciliation failed for {symbol!r}: "
                        f"short lots {short_qty} != net {pos.net}"
                    )
            elif long_qty or short_qty:
                raise LedgerError(
                    f"reconciliation failed for {symbol!r}: flat position "
                    f"but open lots remain"
                )
            for name, lots in (
                ("long", self._book.long_lots.get(symbol, [])),
                ("short", self._book.short_lots.get(symbol, [])),
            ):
                for lot in lots:
                    if lot.quantity <= 0:
                        raise LedgerError(
                            f"reconciliation failed for {symbol!r}: "
                            f"zero/negative {name} lot"
                        )
