"""Property-based invariants for the T1 exchange engine.

These pin down the accounting and matching guarantees that later
milestones (strategies, backtests) rely on:

* cash conservation: ``sum(cash) == sum(starting) - fees_collected``
* inventory neutrality: net position sums to zero across participants
* the book is never crossed after any event
* replay of the recorded event stream reproduces the state hash
* the simulator is byte-deterministic for a fixed ``(seed, scenario)``
  pair, including across ``PYTHONHASHSEED`` values
"""

import os
import subprocess
import sys

from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from aegismm.core.types import Order, OrderState, OrderType, Side, TimeInForce
from aegismm.exchange.engine import ExchangeEngine
from aegismm.exchange.event_log import replay
from aegismm.exchange.fees import FeeConfig
from aegismm.exchange.simulator.scenarios import SCENARIO_NAMES, get_scenario
from aegismm.exchange.simulator.simulator import run_scenario

STARTING = 10**9
PARTICIPANTS = ("a", "b")


def _make_engine(**fees_kw):
    fees = FeeConfig(**fees_kw) if fees_kw else FeeConfig(maker_rate_bps=0, taker_rate_bps=0)
    eng = ExchangeEngine(symbol="S", fees=fees)
    for p in PARTICIPANTS:
        eng.register_participant(p, STARTING)
    return eng


def _order(seq, who, side, order_type, price, qty, tif=None):
    return Order(
        f"o{seq}",
        who,
        "S",
        side,
        order_type,
        price,
        qty,
        seq,
        time_in_force=tif,
    )


# -- global invariants (checked after any sequence of engine events) ----------


def _cash_conserved(eng: ExchangeEngine) -> None:
    total_cash = sum(eng.ledger(p).cash for p in PARTICIPANTS)
    assert total_cash == 2 * STARTING - eng.fees_collected, (
        f"cash conservation broken: {total_cash} != {2 * STARTING} - {eng.fees_collected}"
    )


def _net_position_zero(eng: ExchangeEngine) -> None:
    total = sum(eng.ledger(p).position("S").net for p in PARTICIPANTS)
    assert total == 0, f"inventory not conserved: net sum {total}"


def _book_not_crossed(eng: ExchangeEngine) -> None:
    book = eng._books["S"]
    bid, ask = book.best_price(Side.BUY), book.best_price(Side.SELL)
    if bid is not None and ask is not None:
        assert bid < ask, f"crossed book: bid {bid} >= ask {ask}"


@given(
    maker_price=st.integers(0, 20),
    maker_qty=st.integers(1, 5),
    side=st.sampled_from(list(Side)),
)
@settings(max_examples=50)
def test_resting_limit_cannot_cross_its_own_side(maker_price, maker_qty, side):
    """A fresh resting limit never crosses: with no opposite liquidity it
    simply rests, and the book stays uncrossed by construction."""
    eng = _make_engine()
    eng.submit_order(_order(0, "a", side, OrderType.LIMIT, maker_price, maker_qty))
    _book_not_crossed(eng)
    _cash_conserved(eng)
    _net_position_zero(eng)


@given(
    prices=st.lists(st.integers(0, 20), min_size=0, max_size=8),
    qties=st.lists(st.integers(1, 5), min_size=0, max_size=8),
)
@settings(max_examples=30)
def test_invariants_hold_after_arbitrary_sweep(prices, qties):
    """Any mix of resting limits and market sweeps leaves all invariants
    intact (cash, inventory, uncrossed book)."""
    eng = _make_engine()
    seq = 0
    for px, qty in zip(prices, qties, strict=False):
        eng.submit_order(_order(seq, "a", Side.SELL, OrderType.LIMIT, px, qty))
        seq += 1
    for px, qty in zip(prices, qties, strict=False):
        eng.submit_order(_order(seq, "b", Side.BUY, OrderType.LIMIT, px, qty))
        seq += 1
    for i, _px in enumerate(prices):
        eng.submit_order(_order(seq, "b" if i % 2 else "a", Side.BUY, OrderType.MARKET, None, 3))
        seq += 1
    _cash_conserved(eng)
    _net_position_zero(eng)
    _book_not_crossed(eng)
    # every recorded fill's quantity is positive and its fee non-negative
    for fill in eng.fills:
        assert fill.quantity > 0 and fill.fee >= 0


# -- hypothesis stateful machine: engine under random traffic ---------------


class EngineMachine(RuleBasedStateMachine):
    """Random orders/cancels against the engine; invariants after every step."""

    def __init__(self) -> None:
        super().__init__()
        self.engine = _make_engine()
        self.seq = 0
        self.resting: list[str] = []

    @rule(side=st.sampled_from(list(Side)), price=st.integers(0, 15), qty=st.integers(1, 4))
    def rest_limit(self, side, price, qty):
        who = "a" if (self.seq % 3) else "b"
        oid = f"o{self.seq}"
        self.seq += 1
        self.engine.submit_order(_order(self.seq - 1, who, side, OrderType.LIMIT, price, qty))
        self._prune_resting()
        if self.engine.orders[oid].state is OrderState.ACTIVE:
            self.resting.append(oid)

    @rule(side=st.sampled_from(list(Side)), qty=st.integers(1, 4))
    def market_order(self, side, qty):
        who = "b" if (self.seq % 3) else "a"
        self.seq += 1
        self.engine.submit_order(_order(self.seq - 1, who, side, OrderType.MARKET, None, qty))
        self._prune_resting()

    @rule(who=st.sampled_from(list(PARTICIPANTS)))
    def fok_order(self, who):
        self.seq += 1
        self.engine.submit_order(
            _order(self.seq - 1, who, Side.BUY, OrderType.MARKET, None, 2, tif=TimeInForce.FOK)
        )
        self._prune_resting()

    def _prune_resting(self) -> None:
        self.resting = [
            r for r in self.resting
            if self.engine.orders.get(
                r,
                Order("?", "S", "S", Side.BUY, OrderType.LIMIT, 0, 1, 0, state=OrderState.REJECTED),
            ).state
            in (OrderState.ACTIVE, OrderState.PARTIAL)
        ]

    @rule()
    def cancel_resting(self):
        if not self.resting:
            return
        # Pick a random oid to cancel
        oid = self.resting.pop(0)
        assert self.engine.cancel(oid) is True

    @invariant()
    def invariants_hold(self):
        _cash_conserved(self.engine)
        _net_position_zero(self.engine)
        _book_not_crossed(self.engine)


TestEngineMachine = EngineMachine.TestCase
TestEngineMachine.settings = settings(max_examples=100, stateful_step_count=30)


# -- determinism & replay ----------------------------------------------------


def test_simulator_is_deterministic_within_process():
    for name in SCENARIO_NAMES:
        a = run_scenario(42, get_scenario(name))
        b = run_scenario(42, get_scenario(name))
        assert a.state_hash == b.state_hash
        assert a.summary() == b.summary()


def test_simulator_hash_is_independent_of_python_hash_seed():
    """The state hash must be byte-identical under different
    PYTHONHASHSEED values (the cross-process determinism contract)."""
    from pathlib import Path

    src_dir = str(Path(__file__).resolve().parents[2] / "src")
    code = (
        "import json; "
        "from aegismm.exchange.simulator.scenarios import get_scenario; "
        "from aegismm.exchange.simulator.simulator import run_scenario; "
        "print(json.dumps({n: run_scenario(7, get_scenario(n)).state_hash "
        "for n in ['normal', 'thin_liquidity', 'crash']}))"
    )
    outs = set()
    for seed in ("0", "1", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": src_dir}
        out = subprocess.run(
            [sys.executable, "-P", "-c", code],
            capture_output=True,
            text=True,
            check=True,
            env=env,
        ).stdout
        outs.add(out)
    assert len(outs) == 1, f"state hash depends on PYTHONHASHSEED: {outs}"


def test_replay_of_full_scenario_log_matches_state_hash():
    import copy

    from aegismm.exchange.simulator import simulator as _sim

    symbol = "SIM-1"  # run_scenario default
    for name in ("normal", "toxic_informed_flow"):
        scenario = get_scenario(name)
        result = run_scenario(42, scenario, symbol=symbol)

        def build():
            eng = ExchangeEngine(symbol=symbol)  # default fees, as run_scenario
            eng.register_participant(_sim._MM_ID, _sim._STARTING_CASH)
            eng.register_participant(_sim._FLOW_ID, _sim._STARTING_CASH)
            return eng

        # extract order/cancel events; deepcopy to avoid mutation issues
        events_in = [
            copy.deepcopy(e) for e in result.engine.log.events
            if e.get("event") in ("order", "cancel")
        ]
        rebuilt_log = replay(events_in, build)
        assert rebuilt_log.state_hashes[-1] == result.state_hash, (
            f"replay of {name} diverges from the original state hash"
        )
