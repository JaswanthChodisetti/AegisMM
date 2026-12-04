"""Tests for the explicit order lifecycle."""

import pytest

from aegismm.core.lifecycle import (
    LEGAL_TRANSITIONS,
    TERMINAL_STATES,
    IllegalTransitionError,
    OverfillError,
    apply_fill,
    is_legal,
    transition,
)
from aegismm.core.types import Order, OrderState, OrderType, Side


def _new(**overrides):
    base = {
        "client_order_id": "o1",
        "strategy_id": "s1",
        "symbol": "S",
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "price_ticks": 100,
        "quantity": 4,
        "created_at": 0,
    }
    base.update(overrides)
    return Order(**base)


def _active(**overrides):
    overrides.setdefault("state", OrderState.ACTIVE)
    return _new(**overrides)


# --- legal paths ------------------------------------------------------------


def test_new_to_active():
    assert transition(_new(), OrderState.ACTIVE).state is OrderState.ACTIVE


def test_new_to_rejected():
    assert transition(_new(), OrderState.REJECTED).state is OrderState.REJECTED


def test_active_to_filled_on_complete_fill():
    order = apply_fill(_active(), 4)
    assert order.state is OrderState.FILLED
    assert order.filled_quantity == 4


def test_active_to_partial_on_partial_fill():
    order = apply_fill(_active(), 2)
    assert order.state is OrderState.PARTIAL
    assert order.filled_quantity == 2


def test_partial_to_filled():
    order = apply_fill(_active(state=OrderState.PARTIAL, filled_quantity=2), 2)
    assert order.state is OrderState.FILLED


def test_active_can_be_canceled():
    assert transition(_active(), OrderState.CANCELED).state is OrderState.CANCELED


def test_partial_can_be_canceled():
    order = transition(_active(state=OrderState.PARTIAL, filled_quantity=1), OrderState.CANCELED)
    assert order.state is OrderState.CANCELED
    assert order.filled_quantity == 1


def test_input_order_is_not_mutated():
    original = _active()
    filled = apply_fill(original, 1)
    assert original.state is OrderState.ACTIVE
    assert original.filled_quantity == 0
    assert filled is not original


# --- illegal transitions ----------------------------------------------------


@pytest.mark.parametrize(
    "state", [OrderState.NEW, OrderState.FILLED, OrderState.CANCELED, OrderState.REJECTED]
)
def test_fills_only_accepted_from_active_or_partial(state):
    with pytest.raises(IllegalTransitionError):
        apply_fill(_new(state=state, filled_quantity=0 if state is OrderState.NEW else 4), 1)


def test_new_cannot_go_to_partial_or_filled_or_canceled():
    for target in (OrderState.PARTIAL, OrderState.FILLED, OrderState.CANCELED):
        with pytest.raises(IllegalTransitionError):
            transition(_new(), target)


def test_terminal_states_accept_no_transition():
    for terminal in TERMINAL_STATES:
        for target in OrderState:
            with pytest.raises(IllegalTransitionError):
                transition(_active(state=terminal, filled_quantity=4), target)


def test_new_cannot_be_reapplied_as_new():
    # NEW -> NEW is not a documented transition.
    with pytest.raises(IllegalTransitionError):
        transition(_new(), OrderState.NEW)


def test_rejection_from_terminal_state_is_illegal():
    with pytest.raises(IllegalTransitionError):
        transition(_active(state=OrderState.FILLED, filled_quantity=4), OrderState.REJECTED)


# --- overfill prevention ----------------------------------------------------


def test_overfill_rejected():
    with pytest.raises(OverfillError):
        apply_fill(_active(), 5)  # quantity is 4


def test_partial_then_overfill_rejected():
    partial = apply_fill(_active(), 3)
    assert partial.state is OrderState.PARTIAL
    with pytest.raises(OverfillError):
        apply_fill(partial, 2)  # 3 + 2 > 4


def test_partial_then_exact_remaining_fill_ok():
    partial = apply_fill(_active(), 3)
    complete = apply_fill(partial, 1)
    assert complete.state is OrderState.FILLED


# --- fill quantity validation ----------------------------------------------


def test_zero_fill_rejected():
    with pytest.raises(IllegalTransitionError):
        apply_fill(_active(), 0)


def test_negative_fill_rejected():
    with pytest.raises(IllegalTransitionError):
        apply_fill(_active(), -1)


def test_bool_fill_rejected():
    with pytest.raises(IllegalTransitionError):
        apply_fill(_active(), True)  # bool is an int subclass; explicitly rejected


# --- is_legal table ----------------------------------------------------------


def test_is_legal_matches_table():
    for source, targets in LEGAL_TRANSITIONS.items():
        for target in OrderState:
            assert is_legal(source, target) is (target in targets)


def test_is_legal_rejects_non_state_values():
    with pytest.raises(TypeError):
        is_legal(OrderState.ACTIVE, "filled")
