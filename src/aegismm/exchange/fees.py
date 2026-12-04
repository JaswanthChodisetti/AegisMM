"""Deterministic fee computation for the T1 exchange simulator.

Conventions (binding, documented in docs/T1_NOTES.md):

* All fee math is integer. Rates are expressed in **basis points**
  (1/10000) of notional, kept as ``int`` so no float ever enters a
  module boundary (T0 convention).
* **Rounding rule: truncation toward zero.** For a non-negative rate
  the fee is ``notional * rate_bps // 10_000`` (floor). For a negative
  rate the Python ``//`` operator truncates toward negative infinity,
  which for a *rebate* means the accrued liability magnitude is the
  absolute value of the negative product floored — i.e. ``-
  (notional * rate_bps // 10_000)``. This is fully deterministic and
  is pinned by the boundary tests in ``tests/unit/test_fees.py``.
* A :class:`FeeConfig` may carry a **negative maker rate** (a rebate).
  Because T0 ``Fill.fee`` is validated to be non-negative, a negative
  maker fee is NOT placed in a :class:`~aegismm.core.types.Fill`; it
  is accrued to the exchange as a *rebate liability* and excluded from
  the intra-session cash-conservation identity (see T1_NOTES.md).
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "FeeConfig",
    "compute_fee",
    "TAKER_DEFAULT_BPS",
    "MAKER_DEFAULT_BPS",
]

_BPS_DENOMINATOR = 10_000
# Typical taker-pay defaults: no maker charge, 2 bps taker charge.
MAKER_DEFAULT_BPS = 0
TAKER_DEFAULT_BPS = 2


@dataclass(frozen=True)
class FeeConfig:
    """Integer, basis-point fee schedule.

    * ``maker_rate_bps``: charged to the resting (maker) side. May be
      zero or negative (rebate).
    * ``taker_rate_bps``: charged to the aggressor (taker) side.
      Expected non-negative; a negative taker rate is treated as a
      rebate liability exactly like the maker side.

    Defaults model a typical taker-pay schedule: 0 maker / 2 bps
    taker. Both are overridable, including to zero.
    """

    maker_rate_bps: int = MAKER_DEFAULT_BPS
    taker_rate_bps: int = TAKER_DEFAULT_BPS

    def __post_init__(self) -> None:
        if isinstance(self.maker_rate_bps, bool) or not isinstance(self.maker_rate_bps, int):
            raise TypeError("maker_rate_bps must be an int")
        if isinstance(self.taker_rate_bps, bool) or not isinstance(self.taker_rate_bps, int):
            raise TypeError("taker_rate_bps must be an int")
        if self.maker_rate_bps <= -_BPS_DENOMINATOR or self.taker_rate_bps <= -_BPS_DENOMINATOR:
            raise ValueError("fee rate may not exceed 100% (magnitude <= 10_000 bps)")


def compute_fee(notional_ticks: int, rate_bps: int) -> int:
    """Return the integer fee (signed) for ``notional_ticks`` at ``rate_bps``.

    Positive result = a charge; negative result = a rebate. For the
    charge case this is truncation toward zero; see the module docstring
    for the rebate convention.
    """
    if notional_ticks < 0:
        raise ValueError("notional must be non-negative")
    raw = notional_ticks * rate_bps
    return raw // _BPS_DENOMINATOR
