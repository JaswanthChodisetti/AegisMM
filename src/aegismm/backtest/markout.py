"""Maker-fill markout tracking for toxicity measurement.

A maker fill at simulation tick ``t`` filled at price ``p`` is
revalued at horizon ``h``: the markout is ``side_sign(side) * (mid[t+h] - p)``
— a BUY fill gains when the mid rises, a SELL fill when it falls.
Resolution happens at the top of tick ``t + h`` (after that tick's
mid move, before that tick's new fills are recorded). Fills too late
in the run to resolve at a horizon are counted as unresolved, never
zero-filled.

Integer arithmetic only; no floats, no randomness.
"""

from __future__ import annotations

from aegismm.core.types import Fill, Side

__all__ = ["MarkoutTracker", "side_sign", "DEFAULT_HORIZONS"]

DEFAULT_HORIZONS: tuple[int, ...] = (1, 5, 20)


def side_sign(side: Side) -> int:
    """P&L direction of a fill side: BUY gains on mid up (+1), SELL on down (-1)."""
    return 1 if side is Side.BUY else -1


class MarkoutTracker:
    """Resolve maker-fill markouts at fixed horizons."""

    def __init__(
        self, duration: int, horizons: tuple[int, ...] = DEFAULT_HORIZONS
    ) -> None:
        self._duration = duration
        self._horizons = sorted(horizons)
        self._due: dict[int, list[tuple[int, Fill]]] = {}  # due tick -> [(h, fill)]
        self._values: dict[int, list[int]] = {h: [] for h in self._horizons}
        self._unresolved: dict[int, int] = dict.fromkeys(self._horizons, 0)

    def record_fill(self, fill: Fill, tick: int) -> None:
        """Schedule this fill's markouts for every horizon."""
        for h in self._horizons:
            res = tick + h
            if res < self._duration:
                self._due.setdefault(res, []).append((h, fill))
            else:
                self._unresolved[h] += 1

    def on_tick(self, tick: int, mid: int) -> list[tuple[int, int]]:
        """Resolve all markouts due at this tick; return (h, value) pairs."""
        resolved: list[tuple[int, int]] = []
        for h, fill in self._due.pop(tick, []):
            value = side_sign(fill.side) * (mid - fill.price_ticks)
            self._values[h].append(value)
            resolved.append((h, value))
        return resolved

    def values(self, h: int) -> list[int]:
        """Resolved markout values at horizon h, in resolution order."""
        return list(self._values.get(h, []))

    def adverse_count(self, h: int) -> int:
        """Number of resolved markouts at horizon h that were negative."""
        return sum(1 for v in self._values.get(h, []) if v < 0)

    def unresolved(self, h: int) -> int:
        """Fills too late in the run to resolve at horizon h."""
        return self._unresolved.get(h, 0)
