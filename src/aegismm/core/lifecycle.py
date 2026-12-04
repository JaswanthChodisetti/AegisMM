"""Explicit order lifecycle.

Documented transition rules:

* ``NEW``      -> ``ACTIVE`` (activation) or ``REJECTED`` (pre-trade
  risk rejection).
* ``ACTIVE``   -> ``PARTIAL`` | ``FILLED`` | ``CANCELED`` | ``REJECTED``.
* ``PARTIAL``  -> ``PARTIAL`` | ``FILLED`` | ``CANCELED`` | ``REJECTED``.
* ``FILLED``, ``CANCELED``, ``REJECTED`` are terminal: no exits.

Fill rules:

* Fills apply only to orders in ``ACTIVE`` or ``PARTIAL``.
* A fill quantity must be positive and must not exceed the remaining
  unfilled quantity (overfill rejection).
* A fill that completes the order moves it to ``FILLED``; otherwise to
  ``PARTIAL``.

All functions are pure: they return a new :class:`~aegismm.core.types.Order`
and never mutate the input.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from aegismm.core.types import Order, OrderState

__all__ = [
    "OrderLifecycleError",
    "IllegalTransitionError",
    "OverfillError",
    "LEGAL_TRANSITIONS",
    "TERMINAL_STATES",
    "is_legal",
    "transition",
    "apply_fill",
]


class OrderLifecycleError(Exception):
    """Base error for lifecycle violations."""


class IllegalTransitionError(OrderLifecycleError):
    """Raised when a state transition or fill is applied out of order."""


class OverfillError(OrderLifecycleError):
    """Raised when a fill would exceed the order's unfilled quantity."""


@dataclass(frozen=True)
class _Transition:
    """Table entry kept for readability of the documented rules."""

    source: OrderState
    target: OrderState
    rule: str


LEGAL_TRANSITIONS: dict[OrderState, frozenset[OrderState]] = {
    OrderState.NEW: frozenset({OrderState.ACTIVE, OrderState.REJECTED}),
    OrderState.ACTIVE: frozenset(
        {OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED}
    ),
    OrderState.PARTIAL: frozenset(
        {OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED}
    ),
    OrderState.FILLED: frozenset(),
    OrderState.CANCELED: frozenset(),
    OrderState.REJECTED: frozenset(),
}

TERMINAL_STATES: frozenset[OrderState] = frozenset(
    {OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED}
)


def is_legal(source: OrderState, target: OrderState) -> bool:
    """Return True iff ``source -> target`` is a documented legal transition."""
    if not isinstance(source, OrderState) or not isinstance(target, OrderState):
        raise TypeError("is_legal requires OrderState values")
    return target in LEGAL_TRANSITIONS[source]


def transition(order: Order, new_state: OrderState) -> Order:
    """Return a copy of ``order`` in ``new_state``.

    Raises:
        IllegalTransitionError: if the transition is not documented in
            :data:`LEGAL_TRANSITIONS`.
    """
    if not is_legal(order.state, new_state):
        raise IllegalTransitionError(
            f"illegal order transition {order.state.value} -> {new_state.value} "
            f"(client_order_id={order.client_order_id!r})"
        )
    return replace(order, state=new_state)


def apply_fill(order: Order, quantity: int) -> Order:
    """Return a copy of ``order`` with ``quantity`` units filled.

    Rules (see module docstring):
    * only ``ACTIVE`` / ``PARTIAL`` orders accept fills;
    * ``quantity`` must be a positive int (bool rejected);
    * ``quantity`` must not exceed the remaining unfilled quantity.

    Raises:
        IllegalTransitionError: wrong source state or non-positive quantity.
        OverfillError: fill exceeds the unfilled remainder.
    """
    if order.state not in (OrderState.ACTIVE, OrderState.PARTIAL):
        raise IllegalTransitionError(
            f"cannot apply a fill to an order in state {order.state.value} "
            f"(client_order_id={order.client_order_id!r})"
        )
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise IllegalTransitionError(
            f"fill quantity must be an int, got {type(quantity).__name__}"
        )
    if quantity <= 0:
        raise IllegalTransitionError(f"fill quantity must be positive, got {quantity}")

    remaining = order.quantity - order.filled_quantity
    if quantity > remaining:
        raise OverfillError(
            f"fill of {quantity} exceeds unfilled quantity {remaining} "
            f"(client_order_id={order.client_order_id!r})"
        )

    new_filled = order.filled_quantity + quantity
    new_state = OrderState.FILLED if new_filled == order.quantity else OrderState.PARTIAL
    return replace(order, state=new_state, filled_quantity=new_filled)


__all__ += ["_Transition"]
