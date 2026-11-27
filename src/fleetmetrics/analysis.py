"""Turn metric-layer query results into decision-ready tables (with uncertainty)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as sps

from fleetmetrics import stats

EVENT_COLUMNS: dict[str, str] = {
    "safety_disengagement": "safety_disengagements",
    "nonsafety_disengagement": "nonsafety_disengagements",
    "remote_assist": "remote_assists",
    "hard_brake": "hard_brakes",
}
EVENT_LABELS: dict[str, str] = {
    "safety_disengagement": "Safety disengagements",
    "nonsafety_disengagement": "Non-safety disengagements",
    "remote_assist": "Remote assists",
    "hard_brake": "Hard brakes",
}
STRATA = ["depot_id", "hardware_gen", "weather", "time_of_day"]
BASELINE_RELEASE = "R2026.01"
COMPARISON_COLUMNS = [
    "event_type",
    "release_id",
    "events",
    "baseline_events",
    "autonomous_mi",
    "crude_ratio",
    "crude_lower",
    "crude_upper",
    "crude_p_value",
    "std_ratio",
    "std_lower",
    "std_upper",
    "std_support_share",
    "true_ratio",
]


def weekly_fleet(weekly: pd.DataFrame) -> pd.DataFrame:
    """Fleet-grain weekly series with exact CIs and u-chart signals for safety events."""
    fleet = weekly[weekly["depot_id"] == "FLEET"].reset_index(drop=True).copy()
    k = fleet["safety_disengagements"].to_numpy()
    e = fleet["autonomous_mi"].to_numpy() / 1000.0
    _, lo, hi = stats.poisson_rate_ci(k, e)
    fleet["safety_per_1k_mi_lo"], fleet["safety_per_1k_mi_hi"] = lo, hi
    chart = stats.u_chart(k, e)
    for col in ["center", "lcl", "ucl", "signal", "beyond_limits", "run_of_8"]:
        fleet[f"u_{col}"] = chart[col].to_numpy()
    return fleet


def release_comparison(strata: pd.DataFrame, truth: dict | None = None) -> pd.DataFrame:
    """Each release vs the baseline: crude exact ratio and directly standardized ratio."""
    rows = []
    releases = sorted(r for r in strata["release_id"].unique() if r != BASELINE_RELEASE)
    base = strata[strata["release_id"] == BASELINE_RELEASE]
    for event, col in EVENT_COLUMNS.items():
        for rel in releases:
            cur = strata[strata["release_id"] == rel]
            crude = stats.rate_ratio_test(
                int(cur[col].sum()),
                cur["autonomous_mi"].sum(),
                int(base[col].sum()),
                base["autonomous_mi"].sum(),
            )
            std = stats.standardized_rate_ratio(
                strata, "release_id", rel, BASELINE_RELEASE, col, "autonomous_mi", STRATA
            )
            rows.append(
                {
                    "event_type": event,
                    "release_id": rel,
                    "events": int(cur[col].sum()),
                    "baseline_events": int(base[col].sum()),
                    "autonomous_mi": cur["autonomous_mi"].sum(),
                    "crude_ratio": crude.ratio,
                    "crude_lower": crude.lower,
                    "crude_upper": crude.upper,
                    "crude_p_value": crude.p_value,
                    "std_ratio": std["ratio"],
                    "std_lower": std["lower"],
                    "std_upper": std["upper"],
                    "std_support_share": std["support_share"],
                    "true_ratio": (truth or {}).get("release_mult", {}).get(rel, {}).get(event),
                }
            )
    out = pd.DataFrame(rows, columns=COMPARISON_COLUMNS)
    out["std_significant"] = (out["std_upper"] < 1) | (out["std_lower"] > 1)
    if truth is not None:
        out["std_covers_truth"] = (out["std_lower"] <= out["true_ratio"]) & (
            out["true_ratio"] <= out["std_upper"]
        )
    return out


def power_table(
    strata: pd.DataFrame, n_weeks: int, ratios: tuple[float, ...] = (0.65, 0.8, 0.9)
) -> pd.DataFrame:
    """Miles per arm needed to detect a given improvement in each event type."""
    weekly_mi = strata["autonomous_mi"].sum() / n_weeks
    rows = []
    for event, col in EVENT_COLUMNS.items():
        base = strata[strata["release_id"] == BASELINE_RELEASE]
        rate = base[col].sum() / base["autonomous_mi"].sum()
        for rr in ratios:
            miles = stats.required_exposure_per_arm(rate, rr)
            rows.append(
                {
                    "event_type": event,
                    "baseline_rate_per_1k_mi": 1000 * rate,
                    "rate_ratio": rr,
                    "miles_per_arm": miles,
                    "fleet_weeks_per_arm": miles / weekly_mi,
                }
            )
    return pd.DataFrame(rows)


def depot_funnel(strata: pd.DataFrame, event_col: str = "safety_disengagements") -> pd.DataFrame:
    by = strata.groupby("depot_id", as_index=False).agg(
        events=(event_col, "sum"), autonomous_mi=("autonomous_mi", "sum")
    )
    target = by["events"].sum() / by["autonomous_mi"].sum()
    e = by["autonomous_mi"].to_numpy()
    rate, lo, hi = stats.poisson_rate_ci(by["events"].to_numpy(), e)
    l95, u95 = stats.funnel_limits(target, e, 0.95)
    l998, u998 = stats.funnel_limits(target, e, 0.998)
    by["rate_per_1k_mi"] = 1000 * rate
    by["ci_lower"], by["ci_upper"] = 1000 * lo, 1000 * hi
    by["target_per_1k_mi"] = 1000 * target
    by["status"] = np.select(
        [rate > u998, rate > u95, rate < l998, rate < l95],
        ["above 99.8% limit", "above 95% limit", "below 99.8% limit", "below 95% limit"],
        "within limits",
    )
    return by.sort_values("rate_per_1k_mi", ascending=False).reset_index(drop=True)


def odd_rates(strata: pd.DataFrame, event_col: str = "safety_disengagements") -> pd.DataFrame:
    by = strata.groupby(["weather", "time_of_day"], as_index=False).agg(
        events=(event_col, "sum"), autonomous_mi=("autonomous_mi", "sum")
    )
    rate, lo, hi = stats.poisson_rate_ci(by["events"].to_numpy(), by["autonomous_mi"].to_numpy())
    by["rate_per_1k_mi"], by["ci_lower"], by["ci_upper"] = 1000 * rate, 1000 * lo, 1000 * hi
    return by


def vehicle_watchlist(rolling: pd.DataFrame, multiple: float = 1.5) -> pd.DataFrame:
    """Latest 28-day intervention rate per vehicle, shrunk toward the fleet rate."""
    last_day = rolling["date_day"].max()
    snap = rolling[(rolling["date_day"] == last_day) & (rolling["autonomous_mi_28d"] > 0)]
    snap = snap.reset_index(drop=True)
    eb = stats.empirical_bayes_rates(
        snap["interventions_28d"].to_numpy(), snap["autonomous_mi_28d"].to_numpy() / 1000.0
    )
    out = pd.concat([snap, eb], axis=1)
    # Posterior probability the vehicle's true rate exceeds `multiple` x fleet rate.
    threshold = multiple * out["prior_mean"]
    out["p_exceeds"] = sps.gamma.sf(
        threshold,
        out["prior_alpha"] + out["interventions_28d"],
        scale=1 / (out["prior_beta"] + out["autonomous_mi_28d"] / 1000.0),
    )
    out["flag"] = out["p_exceeds"] > 0.8
    return out.sort_values("posterior_mean", ascending=False).reset_index(drop=True)
