from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from fleetmetrics import stats


def exact_coverage(mu: float, level: float = 0.95) -> float:
    """Exact coverage of the Garwood interval at true mean ``mu`` (no simulation noise)."""
    ks = np.arange(0, int(mu + 20 * np.sqrt(mu) + 30))
    _, lo, hi = stats.poisson_rate_ci(ks, np.ones_like(ks, dtype=float), level)
    covered = (lo <= mu) & (mu <= hi)
    return float(sps.poisson.pmf(ks, mu)[covered].sum())


def test_garwood_known_values():
    rate, lo, hi = stats.poisson_rate_ci(0, 1.0)
    assert rate == 0 and lo == 0
    assert hi == pytest.approx(3.688879, abs=1e-6)  # the "rule of 3.69" for zero events
    _, lo, hi = stats.poisson_rate_ci(10, 2.0)
    assert lo == pytest.approx(4.795389 / 2, abs=1e-6)
    assert hi == pytest.approx(18.390356 / 2, abs=1e-6)


@pytest.mark.parametrize("mu", [0.5, 2.0, 7.3, 25.0, 140.0])
def test_garwood_is_conservative(mu):
    assert exact_coverage(mu) >= 0.95


def test_poisson_ci_validates_inputs():
    with pytest.raises(ValueError):
        stats.poisson_rate_ci(1, 0.0)
    with pytest.raises(ValueError):
        stats.poisson_rate_ci(-1, 1.0)


def test_rate_ratio_null_and_symmetry():
    rr = stats.rate_ratio_test(50, 1000.0, 50, 1000.0)
    assert rr.ratio == pytest.approx(1.0)
    assert rr.p_value == pytest.approx(1.0)
    a = stats.rate_ratio_test(30, 800.0, 55, 1000.0)
    b = stats.rate_ratio_test(55, 1000.0, 30, 800.0)
    assert a.ratio == pytest.approx(1 / b.ratio)
    assert a.lower == pytest.approx(1 / b.upper)
    assert a.upper == pytest.approx(1 / b.lower)
    assert a.p_value == pytest.approx(b.p_value)


def test_rate_ratio_detects_large_difference():
    rr = stats.rate_ratio_test(20, 1000.0, 80, 1000.0)
    assert rr.upper < 1 and rr.p_value < 1e-6


def test_dsr_single_stratum_reduces_to_garwood():
    k, e = 17, 4.2
    dsr = stats.directly_standardized_rate(np.array([k]), np.array([e]), np.array([1.0]))
    rate, lo, hi = stats.poisson_rate_ci(k, e)
    assert dsr.rate == pytest.approx(rate)
    assert dsr.lower == pytest.approx(lo)
    assert dsr.upper == pytest.approx(hi)


def test_dsr_is_mix_invariant_when_rates_are_equal():
    e = np.array([100.0, 400.0, 50.0])
    k = 0.2 * e
    for w in ([1, 1, 1], [5, 1, 0.1], [0, 1, 0]):
        dsr = stats.directly_standardized_rate(k, e, np.array(w, dtype=float))
        assert dsr.rate == pytest.approx(0.2)


def test_standardization_removes_mix_confounding():
    # Group A is exactly 0.5x group B in every stratum, but A drives mostly in the
    # high-risk stratum, so its crude rate looks *worse* than B's (Simpson's paradox).
    rows = []
    for stratum, risk in [("easy", 1.0), ("hard", 10.0)]:
        for group, mult, miles in [
            ("A", 0.5, 900.0 if stratum == "hard" else 100.0),
            ("B", 1.0, 100.0 if stratum == "hard" else 900.0),
        ]:
            rows.append({"g": group, "s": stratum, "mi": miles, "k": risk * mult * miles})
    df = pd.DataFrame(rows)
    a, b = df[df.g == "A"], df[df.g == "B"]
    crude = (a.k.sum() / a.mi.sum()) / (b.k.sum() / b.mi.sum())
    assert crude > 1
    out = stats.standardized_rate_ratio(df, "g", "A", "B", "k", "mi", ["s"])
    assert out["ratio"] == pytest.approx(0.5)
    assert out["lower"] < 0.5 < out["upper"]
    assert out["support_share"] == pytest.approx(1.0)


def test_standardization_uses_common_support_only():
    df = pd.DataFrame(
        {
            "g": ["A", "B", "B"],
            "s": ["x", "x", "y"],
            "mi": [100.0, 100.0, 300.0],
            "k": [10.0, 20.0, 90.0],
        }
    )
    out = stats.standardized_rate_ratio(df, "g", "A", "B", "k", "mi", ["s"])
    assert out["n_strata"] == 1
    assert out["ratio"] == pytest.approx(0.5)
    assert out["support_share"] == pytest.approx(200 / 500)


def test_required_exposure_hits_target_z():
    lam, rr = 0.0005, 0.65
    e = stats.required_exposure_per_arm(lam, rr)
    z = abs(np.log(rr)) / np.sqrt(1 / (lam * e) + 1 / (rr * lam * e))
    assert z == pytest.approx(sps.norm.ppf(0.975) + sps.norm.ppf(0.8))
    assert stats.required_exposure_per_arm(lam, 0.9) > e  # smaller effects cost more
    with pytest.raises(ValueError):
        stats.required_exposure_per_arm(lam, 1.0)


def test_required_exposure_power_by_simulation():
    rng = np.random.default_rng(0)
    lam, rr = 0.01, 0.7
    e = stats.required_exposure_per_arm(lam, rr)
    k0 = rng.poisson(lam * e, 4000)
    k1 = rng.poisson(rr * lam * e, 4000)
    z = np.log(k1 / k0) / np.sqrt(1 / k0 + 1 / k1)
    power = np.mean(np.abs(z) > sps.norm.ppf(0.975))
    assert 0.77 < power < 0.83


def test_u_chart_flags_spike_and_sustained_shift():
    e = np.full(30, 100.0)
    k = np.full(30, 50.0)
    k[5] = 120  # a single spike
    chart = stats.u_chart(k, e)
    assert chart["beyond_limits"].iloc[5]
    assert chart["beyond_limits"].sum() == 1
    k2 = np.concatenate([np.full(15, 45.0), np.full(15, 55.0)])  # small sustained shift
    chart2 = stats.u_chart(k2, e)
    assert not chart2["beyond_limits"].any()
    assert chart2["run_of_8"].iloc[22] and not chart2["run_of_8"].iloc[20]


def test_funnel_limits_narrow_with_exposure():
    lo, hi = stats.funnel_limits(0.5, np.array([10.0, 100.0, 1000.0]), 0.95)
    assert np.all(np.diff(hi - lo) < 0)
    assert np.all(lo < 0.5) and np.all(hi > 0.5)


def test_empirical_bayes_shrinks_low_exposure_more():
    k = np.array([5, 50, 3, 12, 8, 30])
    e = np.array([1.0, 10.0, 1.2, 2.0, 1.5, 4.0])
    eb = stats.empirical_bayes_rates(k, e)
    m = eb["prior_mean"].iloc[0]
    lo = np.minimum(eb["raw_rate"], m)
    hi = np.maximum(eb["raw_rate"], m)
    assert np.all((eb["posterior_mean"] >= lo - 1e-12) & (eb["posterior_mean"] <= hi + 1e-12))
    assert eb["shrinkage"].iloc[0] > eb["shrinkage"].iloc[1]  # 1 unit of exposure vs 10
