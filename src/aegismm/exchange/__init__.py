"""Exchange layer: the T1 deterministic exchange simulator.

Implements :class:`aegismm.core.protocols.Exchange` concretely and stays
fully independent of the tournament adapter (see
``docs/T1_NOTES.md`` for the interface digest and conventions).
"""

from aegismm.exchange.book import OrderBook, RestingOrder
from aegismm.exchange.engine import EngineError, ExchangeEngine
from aegismm.exchange.event_log import EventLog, canonical_json, replay, state_hash
from aegismm.exchange.fees import FeeConfig, compute_fee

__all__ = [
    "EngineError",
    "EventLog",
    "ExchangeEngine",
    "FeeConfig",
    "OrderBook",
    "RestingOrder",
    "canonical_json",
    "compute_fee",
    "replay",
    "state_hash",
]
