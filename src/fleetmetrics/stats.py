"""Inference for event-rate metrics.

Every operating metric in this project is a count of events over an exposure (miles),
so the natural model is Poisson. The functions here turn raw counts into statements
with honest uncertainty:

* :func:`poisson_rate_ci` - exact (Garwood) interval for a single rate.
* :func:`rate_ratio_test` - exact conditional test and CI for a ratio of two rates.
* :func:`directly_standardized_rate` - rate on a reference mix (Fay-Feuer gamma CI).
* :func:`standardized_rate_ratio` - two releases compared on their common strata.
* :func:`funnel_limits` / :func:`u_chart` - "is this unit or week actually unusual?"
* :func:`empirical_bayes_rates` - gamma-Poisson shrinkage for low-exposure units.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats


def _z(level: float) -> float:
    return float(stats.norm.ppf(0.5 + level / 2))


def poisson_rate_ci(
    count: np.ndarray | float, exposure: np.ndarray | float, level: float = 0.95
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Exact Garwood interval for a Poisson rate ``count / exposure``.

    Exact intervals matter here: safety events are rare, and a normal approximation
    produces negative lower bounds (and undercovers) at the counts we actually see.
    """
    k = np.asarray(count, dtype=float)
    e = np.asarray(exposure, dtype=float)
    if np.any(e <= 0):
        raise ValueError("exposure must be positive")
    if np.any(k < 0):
        raise ValueError("count must be non-negative")
    a = 1 - level
    lower = np.where(k > 0, stats.chi2.ppf(a / 2, 2 * k) / 2, 0.0)
    upper = stats.chi2.ppf(1 - a / 2, 2 * (k + 1)) / 2
    return k / e, lower / e, upper / e


@dataclass(frozen=True)
class RateRatio:
    ratio: float
    lower: float
    upper: float
    p_value: float


def rate_ratio_test(k1: int, e1: float, k0: int, e0: float, level: float = 0.95) -> RateRatio:
    """Exact conditional test of ``(k1/e1) / (k0/e0) = 1``.

    Conditional on the total ``k1 + k0``, ``k1`` is binomial with success probability
    ``p = e1*r1 / (e1*r1 + e0*r0)``; a Clopper-Pearson interval on ``p`` maps
    monotonically onto the rate ratio.
    """
    n = k1 + k0
    if n == 0:
        return RateRatio(float("nan"), 0.0, float("inf"), 1.0)
    a = 1 - level
    p_lo = stats.beta.ppf(a / 2, k1, n - k1 + 1) if k1 > 0 else 0.0
    p_hi = stats.beta.ppf(1 - a / 2, k1 + 1, n - k1) if k1 < n else 1.0

    def to_ratio(p: float) -> float:
        return float("inf") if p >= 1 else (p / (1 - p)) * (e0 / e1)

    ratio = (k1 / e1) / (k0 / e0) if k0 > 0 else float("inf")
    p_value = stats.binomtest(k1, n, e1 / (e1 + e0)).pvalue
    return RateRatio(ratio, to_ratio(p_lo), to_ratio(p_hi), float(p_value))


@dataclass(frozen=True)
class StandardizedRate:
    rate: float
    lower: float
    upper: float
    variance: float


def directly_standardized_rate(
    counts: np.ndarray, exposures: np.ndarray, weights: np.ndarray, level: float = 0.95
) -> StandardizedRate:
    """Directly standardized rate with the Fay & Feuer (1997) gamma interval.

    ``weights`` give the reference population's stratum mix and are normalized to sum
    to one. The gamma interval stays conservative even with sparse strata, where the
    usual normal interval undercovers badly.
    """
    k = np.asarray(counts, dtype=float)
    e = np.asarray(exposures, dtype=float)
    w = np.asarray(weights, dtype=float)
    if not (len(k) == len(e) == len(w)):
        raise ValueError("counts, exposures and weights must align")
    if np.any(e <= 0):
        raise ValueError("every stratum needs positive exposure")
    w = w / w.sum()
    wi = w / e
    y = float(np.sum(wi * k))
    v = float(np.sum(wi**2 * k))
    wm = float(wi.max())
    a = 1 - level
    lower = 0.0 if y == 0 else v / (2 * y) * stats.chi2.ppf(a / 2, 2 * y**2 / v)
    upper = (
        (v + wm**2) / (2 * (y + wm)) * stats.chi2.ppf(1 - a / 2, 2 * (y + wm) ** 2 / (v + wm**2))
    )
    return StandardizedRate(y, float(lower), float(upper), v)


def standardized_rate_ratio(
    strata: pd.DataFrame,
    group_col: str,
    group: str,
    reference_group: str,
    count_col: str,
    exposure_col: str,
    strata_cols: list[str],
    level: float = 0.95,
) -> dict[str, float]:
    """Compare two groups on the strata both of them observed (common support).

    The reference mix is the pooled exposure of the two groups in those strata. The CI
    uses the delta method on the log ratio of the two standardized rates.
    """
    pivot = strata.pivot_table(
        index=strata_cols, columns=group_col, values=[count_col, exposure_col], aggfunc="sum"
    )
    exp_a = pivot[(exposure_col, group)]
    exp_b = pivot[(exposure_col, reference_group)]
    support = (exp_a > 0) & (exp_b > 0)
    pivot = pivot[support.fillna(False)]
    weights = (pivot[(exposure_col, group)] + pivot[(exposure_col, reference_group)]).to_numpy()
    a = directly_standardized_rate(
        pivot[(count_col, group)].to_numpy(), pivot[(exposure_col, group)].to_numpy(), weights
    )
    b = directly_standardized_rate(
        pivot[(count_col, reference_group)].to_numpy(),
        pivot[(exposure_col, reference_group)].to_numpy(),
        weights,
    )
    total_exposure = strata.loc[strata[group_col].isin([group, reference_group]), exposure_col]
    out = {
        "rate": a.rate,
        "reference_rate": b.rate,
        "ratio": float("nan"),
        "lower": float("nan"),
        "upper": float("nan"),
        "n_strata": len(pivot),
        "support_share": float(weights.sum() / total_exposure.sum()),
    }
    if a.rate > 0 and b.rate > 0:
        se = np.sqrt(a.variance / a.rate**2 + b.variance / b.rate**2)
        z = _z(level)
        out.update(
            ratio=a.rate / b.rate,
            lower=a.rate / b.rate * np.exp(-z * se),
            upper=a.rate / b.rate * np.exp(z * se),
        )
    return out


def required_exposure_per_arm(
    base_rate: float, rate_ratio: float, alpha: float = 0.05, power: float = 0.80
) -> float:
    """Exposure per arm for a two-sided Wald test on the log rate ratio.

    With equal exposure ``E`` per arm, ``Var(log RR) ~ 1/(lambda E) + 1/(RR lambda E)``,
    so ``E = (z_{1-a/2} + z_{power})^2 (1 + 1/RR) / (lambda log(RR)^2)``.
    """
    if base_rate <= 0 or rate_ratio <= 0 or rate_ratio == 1:
        raise ValueError("base_rate must be > 0 and rate_ratio > 0, != 1")
    z = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)
    return float(z**2 * (1 + 1 / rate_ratio) / (base_rate * np.log(rate_ratio) ** 2))


def funnel_limits(
    target_rate: float, exposures: np.ndarray, level: float
) -> tuple[np.ndarray, np.ndarray]:
    """Control limits for observed rates at each exposure, under ``target_rate``.

    Uses the continuous (chi-square) form of the exact Poisson quantiles, which gives
    smooth funnels instead of the staircase of integer quantiles.
    """
    e = np.asarray(exposures, dtype=float)
    mu = target_rate * e
    a = 1 - level
    lower = stats.chi2.ppf(a / 2, 2 * mu) / 2
    upper = stats.chi2.ppf(1 - a / 2, 2 * (mu + 1)) / 2
    return lower / e, upper / e


def u_chart(counts: np.ndarray, exposures: np.ndarray, sigma: float = 3.0) -> pd.DataFrame:
    """Shewhart u-chart for rates with per-point limits, plus a run rule.

    Flags a point outside ``sigma`` limits, or the 8th consecutive point on one side of
    the center line (a sustained shift too small for any single point to trip).
    """
    k = np.asarray(counts, dtype=float)
    e = np.asarray(exposures, dtype=float)
    center = k.sum() / e.sum()
    half = sigma * np.sqrt(center / e)
    rate = k / e
    df = pd.DataFrame(
        {
            "rate": rate,
            "center": center,
            "lcl": np.maximum(center - half, 0.0),
            "ucl": center + half,
        }
    )
    side = np.sign(rate - center)
    run = np.zeros(len(side), dtype=int)
    for i, s in enumerate(side):
        run[i] = (run[i - 1] + 1) if i > 0 and s != 0 and s == side[i - 1] else int(s != 0)
    df["beyond_limits"] = (rate > df["ucl"]) | (rate < df["lcl"])
    df["run_of_8"] = run >= 8
    df["signal"] = df["beyond_limits"] | df["run_of_8"]
    return df


def empirical_bayes_rates(
    counts: np.ndarray, exposures: np.ndarray, level: float = 0.90
) -> pd.DataFrame:
    """Gamma-Poisson shrinkage (Clayton & Kaldor method-of-moments prior).

    A vehicle with 300 miles and one event has a raw rate that looks alarming and means
    little. The posterior mean ``(k + alpha) / (e + beta)`` pulls each unit toward the
    fleet rate in proportion to how little exposure backs its own estimate.
    """
    k = np.asarray(counts, dtype=float)
    e = np.asarray(exposures, dtype=float)
    keep = e > 0
    m = k[keep].sum() / e[keep].sum()
    raw = np.divide(k, e, out=np.full_like(k, np.nan), where=keep)
    s2 = np.sum(e[keep] * (raw[keep] - m) ** 2) / e[keep].sum()
    prior_var = s2 - m / e[keep].mean()
    if prior_var <= 0:
        # No detectable between-unit variation: complete pooling.
        prior_var = m**2 * 1e-6
    alpha = m**2 / prior_var
    beta = m / prior_var
    post_a = k + alpha
    post_b = e + beta
    a = 1 - level
    return pd.DataFrame(
        {
            "raw_rate": raw,
            "posterior_mean": post_a / post_b,
            "lower": stats.gamma.ppf(a / 2, post_a, scale=1 / post_b),
            "upper": stats.gamma.ppf(1 - a / 2, post_a, scale=1 / post_b),
            "shrinkage": beta / (e + beta),
            "prior_mean": m,
            "prior_alpha": alpha,
            "prior_beta": beta,
        }
    )
