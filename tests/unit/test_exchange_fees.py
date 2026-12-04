"""Unit tests for the T1 integer fee schedule."""

import pytest

from aegismm.exchange.fees import (
    MAKER_DEFAULT_BPS,
    TAKER_DEFAULT_BPS,
    FeeConfig,
    compute_fee,
)


def test_fee_truncates_toward_zero_for_charges():
    # notional 9999 at 100 bps (1%): 999900 // 10000 = 99 (floor)
    assert compute_fee(9999, 100) == 99
    assert compute_fee(9999, 0) == 0
    assert compute_fee(0, 10_000) == 0
    assert compute_fee(10_000, 10_000) == 10_000  # 100% of notional


def test_negative_rate_is_rebate_with_same_magnitude_rule():
    # Python floor division: 9999 * -100 // 10000 = -999900 // 10000 = -100
    assert compute_fee(9999, -100) == -100
    assert compute_fee(1000, -10_000) == -1000


def test_negative_notional_rejected():
    with pytest.raises(ValueError):
        compute_fee(-1, 100)


def test_rate_may_not_exceed_100_percent_magnitude():
    # Only the negative (rebate) direction is magnitude-capped, and
    # -10_000 itself is rejected (must be strictly > -100%).
    with pytest.raises(ValueError):
        FeeConfig(maker_rate_bps=-10_001)
    with pytest.raises(ValueError):
        FeeConfig(maker_rate_bps=-10_000)
    with pytest.raises(ValueError):
        FeeConfig(taker_rate_bps=-10_001)
    assert FeeConfig(maker_rate_bps=-9_999)  # just under -100% is allowed


def test_defaults_are_taker_pay():
    assert FeeConfig().maker_rate_bps == MAKER_DEFAULT_BPS == 0
    assert FeeConfig().taker_rate_bps == TAKER_DEFAULT_BPS == 2


def test_non_int_rate_rejected():
    with pytest.raises(TypeError):
        FeeConfig(maker_rate_bps=True)  # bool is not a bps value
    with pytest.raises(TypeError):
        FeeConfig(taker_rate_bps=0.5)
