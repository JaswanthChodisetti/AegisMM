"""T2 Risk Engine: deterministic order validation before exchange submission.

Design rules (binding):

* **Integer arithmetic only.** All limits, positions, PnL are tracked in
  integer ticks or base units. No floats, no rounding.
* **Deterministic.** No wall clock, no RNG. All state is derived from
  the order stream and market data.
* **Cancel path always allowed.** Risk never blocks cancels; only
  order submissions are validated.
* **Kill switch states:** ACTIVE (normal), LATCHED (blocked).
"""

from __future__ import annotations

from dataclasses import dataclass

from aegismm.core.ledger import FIFOLedger
from aegismm.core.types import MarketState, Order, RiskVerdict, Side

__all__ = ["RiskConfig", "RiskEngine", "KILLSWITCH_ACTIVE", "KILLSWITCH_LATCHED"]

# Kill switch states
KILLSWITCH_ACTIVE = "active"
KILLSWITCH_LATCHED = "latched"


@dataclass(frozen=True)
class RiskConfig:
    """Risk limit configuration.

    All values are integers in their native units:
    - max_position: base units per symbol (absolute value)
    - max_order_qty: base units per order
    - max_gross_exposure: base units (long + short or absolute total)
    - max_loss_limit: ticks (negative PnL threshold)
    - kill_switch: "active" or "latched"
    """

    max_position: int = 0
    max_order_qty: int = 0
    max_gross_exposure: int = 0
    max_loss_limit: int = 0
    kill_switch: str = KILLSWITCH_ACTIVE

    def __post_init__(self) -> None:
        if self.max_position < 0:
            raise ValueError("max_position must be non-negative")
        if self.max_order_qty < 0:
            raise ValueError("max_order_qty must be non-negative")
        if self.max_gross_exposure < 0:
            raise ValueError("max_gross_exposure must be non-negative")
        if self.max_loss_limit < 0:
            raise ValueError("max_loss_limit must be non-negative")
        if self.kill_switch not in (KILLSWITCH_ACTIVE, KILLSWITCH_LATCHED):
            raise ValueError(
                f"kill_switch must be 'active' or 'latched', got {self.kill_switch!r}"
            )


class RiskEngine:
    """Deterministic risk validation engine implementing RiskCheck protocol.

    Tracks per-strategy positions and PnL via FIFOLedgers. All arithmetic
    is integer-only and deterministic.

    Usage:
        config = RiskConfig(max_position=1000, max_order_qty=50)
        engine = RiskEngine(config, ledger_factory)

        verdict = engine.check(order, market_state)
        if verdict.approved:
            exchange.submit_order(order)
    """

    def __init__(self, config: RiskConfig, ledger_factory=None) -> None:
        """Create a risk engine with the given configuration.

        Args:
            config: Risk limit configuration
            ledger_factory: Optional callable returning FIFOLedger for a
                strategy_id. If None, ledgers are created lazily on demand.
        """
        if not isinstance(config, RiskConfig):
            raise TypeError(f"config must be RiskConfig, got {type(config).__name__}")
        self._config = config
        self._ledger_factory = ledger_factory
        self._ledgers: dict[str, FIFOLedger] = {}
        self._timestamp = 0

    def _get_ledger(self, strategy_id: str) -> FIFOLedger:
        """Get or create the ledger for a strategy."""
        if strategy_id not in self._ledgers:
            if self._ledger_factory is not None:
                self._ledgers[strategy_id] = self._ledger_factory(strategy_id)
            else:
                self._ledgers[strategy_id] = FIFOLedger(starting_cash_ticks=0)
        return self._ledgers[strategy_id]

    def check(self, order: Order, market: MarketState) -> RiskVerdict:
        """Evaluate one order against risk limits and market state.

        Args:
            order: The order to validate (expected to have state=NEW)
            market: Current market state for the order's symbol

        Returns:
            RiskVerdict with approved=True if safe, False with reason if blocked.
        """
        self._timestamp += 1
        ts = self._timestamp

        # 1. Check kill switch
        if self._config.kill_switch == KILLSWITCH_LATCHED:
            return RiskVerdict(
                client_order_id=order.client_order_id,
                approved=False,
                reason="kill_switch_latched",
                decision_at=ts,
            )

        # 2. Check order quantity limits
        if self._config.max_order_qty > 0 and order.quantity > self._config.max_order_qty:
            return RiskVerdict(
                client_order_id=order.client_order_id,
                approved=False,
                reason=f"order_qty_exceeds_limit: {order.quantity} > {self._config.max_order_qty}",
                decision_at=ts,
            )

        # 3. Check market state validity (derived from BookSnapshot)
        # A negative spread indicates crossed book (bid > ask)
        # MarketState is derived from BookSnapshot which validates bid < ask,
        # but we check for data integrity issues
        if market.spread_ticks < 0:
            return RiskVerdict(
                client_order_id=order.client_order_id,
                approved=False,
                reason="invalid_market_state: negative_spread",
                decision_at=ts,
            )

        # 4. Get ledger and check inventory limits
        ledger = self._get_ledger(order.strategy_id)
        pos = ledger.position(order.symbol)
        current_pos = pos.net

        if order.side is Side.BUY:
            new_pos = current_pos + order.quantity
        else:
            new_pos = current_pos - order.quantity

        # 5. Check position limit
        if self._config.max_position > 0 and abs(new_pos) > self._config.max_position:
            return RiskVerdict(
                client_order_id=order.client_order_id,
                approved=False,
                reason=f"position_exceeds_limit: {abs(new_pos)} > {self._config.max_position}",
                decision_at=ts,
            )

        # 6. Check gross exposure limit
        if self._config.max_gross_exposure > 0 and abs(new_pos) > self._config.max_gross_exposure:
            reason = f"exposure_exceeds_limit: {abs(new_pos)} > {self._config.max_gross_exposure}"
            return RiskVerdict(
                client_order_id=order.client_order_id,
                approved=False,
                reason=reason,
                decision_at=ts,
            )

        # 7. Check loss limit (unrealized PnL impact)
        # Note: loss limit check would require comparing unrealized PnL
        # before and after the hypothetical position change.
        # This is a placeholder for future implementation.
        # The check would be: unrealized_pnl(abs(current_pos + change)) <= max_loss_limit
        # TODO: implement loss limit simulation
        pass

        # All checks passed
        return RiskVerdict(
            client_order_id=order.client_order_id,
            approved=True,
            reason="approved",
            decision_at=ts,
        )

    @property
    def config(self) -> RiskConfig:
        """The risk configuration."""
        return self._config

    @property
    def timestamp(self) -> int:
        """Current tick count."""
        return self._timestamp