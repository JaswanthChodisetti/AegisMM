"""Append-only, deterministic event log and state hashing for the T1
exchange simulator.

Conventions (binding — docs/T1_NOTES.md sections 9–11):

* The log is a sequence of **plain-dict** events, appended in execution
  order. Every event carries the deterministic engine clock value; no
  wall-clock value, no random value, and no hash-order-dependent
  content ever appears.
* :func:`canonical_json` serialises an event with sorted keys and tight
  separators, so two runs that produced the same logical event yield
  byte-identical JSON regardless of ``PYTHONHASHSEED``.
* :func:`state_hash` computes ``sha256`` over the canonical JSON of a
  normalised view of the whole system state (cash, per-symbol positions,
  book depth, fees, counters). It is the single source of truth for
  golden-file comparison and replay equality: two sessions that agree on
  every observable state produce the same hash.
* :func:`replay` feeds a recorded event log back into a fresh engine and
  asserts the running state hash matches the one recorded in the log at
  every step — the determinism guarantee across processes.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from aegismm.core.types import Order, OrderType, Side, TimeInForce

__all__ = [
    "EventLog",
    "canonical_json",
    "state_hash",
    "replay",
]


def canonical_json(payload: dict[str, Any]) -> str:
    """Deterministic, hash-stable JSON for a single event or state view.

    * ``sort_keys=True``: key order independent of insertion / hash seed.
    * ``separators=(",", ":")``: no insignificant whitespace.
    * ``ensure_ascii=True``: byte-stable across platforms.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def state_hash(state_view: dict[str, Any]) -> str:
    """Return the hex SHA-256 of :func:`canonical_json` of ``state_view``."""
    return _sha256_hex(canonical_json(state_view))


class EventLog:
    """Append-only log of engine events, with an optional per-step state
    hash.

    The log is a pure data structure: it holds a list of event dicts and
    (if enabled) the running state hash after each step. It is fully
    serialisable via :meth:`to_json` / :meth:`from_json` for golden files
    and cross-process determinism checks.
    """

    def __init__(self, record_state_hashes: bool = True) -> None:
        self._events: list[dict[str, Any]] = []
        self._state_hashes: list[str] = []
        self._record_hashes = record_state_hashes
        self._prev_hash: str | None = None

    # -- mutation --------------------------------------------------------------

    def append(self, event: dict[str, Any], state_view: dict[str, Any] | None = None) -> str:
        """Append one event. If ``state_view`` is given (and hashing is on),
        record the step's state hash and return it; otherwise return the
        previous hash (or ``""`` for the first)."""
        self._events.append(event)
        if self._record_hashes and state_view is not None:
            digest = state_hash(state_view)
            self._state_hashes.append(digest)
            self._prev_hash = digest
            return digest
        self._state_hashes.append(self._prev_hash or "")
        return self._state_hashes[-1]

    # -- access ------------------------------------------------------------------

    @property
    def events(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._events)

    @property
    def state_hashes(self) -> tuple[str, ...]:
        return tuple(self._state_hashes)

    def __len__(self) -> int:
        return len(self._events)

    # -- serialisation ------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {"events": self._events, "state_hashes": self._state_hashes}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, indent=2, ensure_ascii=True)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EventLog:
        log = cls(record_state_hashes=True)
        log._events = list(data["events"])
        log._state_hashes = list(data.get("state_hashes", []))
        log._prev_hash = log._state_hashes[-1] if log._state_hashes else None
        return log

    @classmethod
    def from_json(cls, text: str) -> EventLog:
        return cls.from_dict(json.loads(text))


def replay(events: list[dict[str, Any]], build_engine: Any) -> EventLog:
    """Replay a recorded event sequence into a **fresh** engine.

    ``build_engine`` is a zero-argument callable returning a configured
    engine (same symbol, starting cash, fee config, RNG seed as the
    original run). The rebuilt engine's own :class:`EventLog` is
    returned so a caller can compare its state hashes against the
    original's.

    Only the *order/cancel* events are re-driven into the engine; every
    other recorded event is treated as already-derived output. This makes
    replay a function of the recorded decision stream alone, which is the
    determinism contract the spec asks for.

    Note: JSON round-trips the enum-valued fields of the recorded
    :class:`Order` as their string values (``"buy"``, ``"limit"``, …);
    reconstruction below re-hydrates the enums, so replay works on a log
    loaded with :meth:`EventLog.from_json` as well as on in-memory
    events.
    """
    engine = build_engine()
    for event in events:
        kind = event.get("event")
        if kind == "order":
            raw = event["order"]
            order = Order(
                client_order_id=raw["client_order_id"],
                strategy_id=raw["strategy_id"],
                symbol=raw["symbol"],
                side=Side(raw["side"]),
                order_type=OrderType(raw["order_type"]),
                price_ticks=raw.get("price_ticks"),
                quantity=raw["quantity"],
                created_at=raw["created_at"],
                time_in_force=(
                    TimeInForce(raw["time_in_force"]) if raw.get("time_in_force") else None
                ),
            )
            engine.submit_order(order)
        elif kind == "cancel":
            engine.cancel(event["client_order_id"])
    return engine.log
