"""Every reported rate with its n and a 95% interval (archive/stats.py)."""
import pytest

from archive import stats


def test_wilson_matches_known_values():
    low, high = stats.wilson(4, 49)
    assert round(low, 3) == 0.032 and round(high, 3) == 0.192          # the tag-v4 agreed-tag sample
    low, high = stats.wilson(45, 45)
    assert round(low, 3) == 0.921 and high == 1.0                       # 45 of 45: at least about 92%
    assert stats.wilson(0, 60)[1] == pytest.approx(0.06, abs=0.001)     # close to the rule of three (3/60)
    assert stats.wilson(0, 0) is None


def test_rate_and_shown():
    assert stats.rate(5, 50) == {"k": 5, "n": 50, "rate": 0.1, "low": 0.043, "high": 0.214}
    assert stats.shown(4, 49) == "8% (4 of 49; 95% interval 3–19%)"
    assert stats.shown(0, 0) == "– (0 of 0)"
    with pytest.raises(ValueError):
        stats.wilson(5, 4)
