"""T1 engine benchmark.

Measures wall-clock cost of the deterministic matching engine under a
fixed, representative workload. No perf claim is made beyond the number
printed; the point is that a regression is visible.

Run::

    PYTHONPATH=src python benchmarks/bench_engine.py
"""

from __future__ import annotations

import time

from aegismm.core.types import Order, OrderType, Side, TimeInForce
from aegismm.exchange.engine import ExchangeEngine
from aegismm.exchange.fees import FeeConfig

SYMBOL = "SIM-1"
STARTING_CASH = 10**9
TICKS = 5_000
MAKER_DEPTH = 20


def _build() -> ExchangeEngine:
    eng = ExchangeEngine(symbol=SYMBOL, fees=FeeConfig(maker_rate_bps=0, taker_rate_bps=2))
    for who in ("m1", "m2", "t"):
        eng.register_participant(who, STARTING_CASH)
    return eng


def _seed_depth(eng: ExchangeEngine) -> None:
    for i in range(MAKER_DEPTH):
        eng.submit_order(
            Order(f"b{i}", "m1", SYMBOL, Side.BUY, OrderType.LIMIT, 10_000 - 2 * i, 50, 0)
        )
        eng.submit_order(
            Order(f"a{i}", "m2", SYMBOL, Side.SELL, OrderType.LIMIT, 10_001 + 2 * i, 50, 0)
        )


def _run_ticks(eng: ExchangeEngine, n: int) -> None:
    for i in range(n):
        side = Side.BUY if i % 2 else Side.SELL
        tif = TimeInForce.FOK if i % 97 == 0 else TimeInForce.IOC
        eng.submit_order(
            Order(
                f"t{i}", "t", SYMBOL, side, OrderType.MARKET, None, 3, i, time_in_force=tif
            )
        )
        if i % 13 == 0:
            eng.cancel(f"b{i % MAKER_DEPTH}")
            eng.cancel(f"a{i % MAKER_DEPTH}")
            _seed_depth(eng)


def main() -> None:
    # warm-up (import-time allocations, cache fill) — not measured
    warm = _build()
    _seed_depth(warm)
    _run_ticks(warm, 100)

    eng = _build()
    _seed_depth(eng)
    start = time.perf_counter()
    _run_ticks(eng, TICKS)
    elapsed = time.perf_counter() - start

    fills = len(eng.fills)
    events = len(eng.log.events)
    print(f"ticks={TICKS} fills={fills} log_events={events}")
    print(f"wall={elapsed:.3f}s  ticks/s={TICKS / elapsed:,.0f}  "
          f"events/s={events / elapsed:,.0f}")


if __name__ == "__main__":
    main()
