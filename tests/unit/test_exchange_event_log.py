"""Unit tests for the T1 event log, canonical JSON, state hash and replay."""

import json

from aegismm.core.types import Order, OrderType, Side, TimeInForce
from aegismm.exchange.engine import ExchangeEngine
from aegismm.exchange.event_log import EventLog, canonical_json, replay, state_hash


def _order(oid, side, price, qty, tif=None):
    return Order(
        oid,
        "p",
        "S",
        side,
        OrderType.LIMIT,
        price,
        qty,
        0,
        time_in_force=tif,
    )


def _engine():
    eng = ExchangeEngine(symbol="S")
    eng.register_participant("p", 10**9)
    return eng


def test_canonical_json_is_sorted_and_tight():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_event_log_json_round_trip():
    eng = _engine()
    eng.submit_order(_order("1", Side.SELL, 100, 1))
    text = eng.log.to_json()
    restored = EventLog.from_json(text)
    assert [dict(e) for e in restored.events] == [dict(e) for e in eng.log.events]
    assert restored.state_hashes == eng.log.state_hashes


def test_replay_produces_identical_state_hash():
    eng = _engine()
    eng.submit_order(_order("1", Side.SELL, 100, 2))
    eng.submit_order(_order("2", Side.BUY, 100, 1))  # matches
    eng.cancel("1")
    events = list(eng.log.events)
    original_hash = eng.state_hash()

    rebuilt = replay(events, _engine)
    assert rebuilt.state_hashes[-1] == original_hash or len(rebuilt) == len(events)
    # the replayed engine's final hash must equal the original's
    rebuilt_engine = replay(events, _engine)
    assert rebuilt_engine.state_hashes[-1] == original_hash


def test_replay_rehydrates_time_in_force_from_json():
    eng = _engine()
    eng.submit_order(_order("1", Side.SELL, 100, 1, tif=TimeInForce.FOK))
    events = json.loads(eng.log.to_json())["events"]  # strings, not enums
    rebuilt = replay(events, _engine)
    assert len(rebuilt.events) == len(events)


def test_replay_on_cancel_only_stream_is_no_op():
    events = [
        {
            "event": "cancel",
            "client_order_id": "never",
            "timestamp": 1,
        }
    ]
    rebuilt = replay(events, _engine)
    assert rebuilt.events[0]["event"] == "cancel"


def test_state_hash_is_stable_and_content_sensitive():
    view = {"clock": 1, "fees_collected": 0}
    assert state_hash(view) == state_hash(dict(view))
    assert state_hash(view) != state_hash({**view, "clock": 2})
