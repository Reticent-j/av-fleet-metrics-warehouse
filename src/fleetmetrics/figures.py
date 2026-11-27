"""Static report figures (PNG) for the README."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FixedFormatter, FixedLocator, NullFormatter

from fleetmetrics import stats
from fleetmetrics.analysis import EVENT_LABELS
from fleetmetrics.plotting import (
    GRID,
    INK,
    INK_2,
    MUTED,
    SEQ_BLUE,
    SERIES,
    STATUS,
    SURFACE,
    apply_style,
    save,
)


def weekly_control_chart(fleet: pd.DataFrame, releases: pd.DataFrame, path: Path) -> Path:
    apply_style()
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = pd.to_datetime(fleet["week_start"])
    ax.step(x, fleet["u_ucl"], where="mid", color=MUTED, lw=1, label="3σ control limits")
    ax.step(x, fleet["u_lcl"], where="mid", color=MUTED, lw=1)
    ax.axhline(fleet["u_center"].iloc[0], color=INK_2, lw=1, label="Center (pooled rate)")
    ax.plot(
        x,
        fleet["safety_per_1k_mi"],
        color=SERIES[0],
        marker="o",
        ms=5,
        lw=2,
        label="Weekly rate",
        zorder=3,
    )
    sig = fleet[fleet["u_signal"]]
    if len(sig):
        ax.scatter(
            pd.to_datetime(sig["week_start"]),
            sig["safety_per_1k_mi"],
            s=70,
            color=STATUS["critical"],
            marker="D",
            zorder=4,
            label="Control signal",
        )
    top = ax.get_ylim()[1]
    for r in releases.itertuples(index=False):
        d = pd.Timestamp(r.released_on)
        if x.min() <= d <= x.max():
            ax.axvline(d, color=MUTED, lw=0.8)
            ax.text(d, top, f" {r.release_id}", color=INK_2, fontsize=8, va="top")
    ax.set_ylim(0, top * 1.02)
    ax.set_ylabel("Safety disengagements / 1k autonomous mi")
    ax.set_title("Fleet safety-disengagement rate, weekly u-chart")
    ax.legend(loc="upper right", ncol=4, bbox_to_anchor=(1, -0.12))
    return save(fig, path)


def release_ratios(comparison: pd.DataFrame, path: Path) -> Path:
    apply_style()
    events = list(EVENT_LABELS)
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.2), sharex=True, layout="constrained")
    ticks = [0.5, 0.7, 1.0, 1.4, 2.0]
    for ax, event in zip(axes.flat, events, strict=True):
        d = comparison[comparison["event_type"] == event].reset_index(drop=True)
        y = np.arange(len(d))[::-1]
        ax.axvline(1, color=MUTED, lw=1)
        ax.hlines(y + 0.14, d["crude_lower"], d["crude_upper"], color=SERIES[1], lw=2)
        ax.scatter(
            d["crude_ratio"],
            y + 0.14,
            s=40,
            facecolor=SURFACE,
            edgecolor=SERIES[1],
            linewidth=1.8,
            zorder=3,
            label="Crude rate ratio (exact CI)",
        )
        ax.hlines(y - 0.14, d["std_lower"], d["std_upper"], color=SERIES[0], lw=2)
        ax.scatter(
            d["std_ratio"],
            y - 0.14,
            s=40,
            color=SERIES[0],
            zorder=3,
            label="Mix-standardized ratio (Fay-Feuer CI)",
        )
        if d["true_ratio"].notna().all():
            ax.scatter(
                d["true_ratio"],
                y,
                marker="|",
                s=260,
                color=INK,
                linewidth=2,
                zorder=4,
                label="Simulation ground truth",
            )
        ax.set_yticks(y, d["release_id"])
        ax.set_ylim(-0.6, len(d) - 0.4)
        ax.set_title(EVENT_LABELS[event], fontsize=11)
        ax.set_xscale("log")
        ax.set_xlim(0.45, 2.2)
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.xaxis.set_major_formatter(FixedFormatter([f"{t:g}" for t in ticks]))
        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.grid(axis="y", visible=False)
    for ax in axes[1]:
        ax.set_xlabel("Rate ratio vs R2026.01 (log scale)")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncol=3)
    fig.suptitle(
        "Release comparison: crude vs mix-standardized rate ratios",
        x=0.01,
        ha="left",
        fontsize=13,
        fontweight="semibold",
        color=INK,
    )
    return save(fig, path)


def depot_funnel(funnel: pd.DataFrame, path: Path) -> Path:
    apply_style()
    fig, ax = plt.subplots(figsize=(8.5, 5))
    target = funnel["target_per_1k_mi"].iloc[0] / 1000
    grid = np.linspace(
        funnel["autonomous_mi"].min() * 0.6, funnel["autonomous_mi"].max() * 1.2, 300
    )
    l95, u95 = stats.funnel_limits(target, grid, 0.95)
    l998, u998 = stats.funnel_limits(target, grid, 0.998)
    ax.plot(grid, 1000 * u95, color=MUTED, lw=1, label="95% limits")
    ax.plot(grid, 1000 * l95, color=MUTED, lw=1)
    ax.plot(grid, 1000 * u998, color=INK_2, lw=1.2, label="99.8% limits")
    ax.plot(grid, 1000 * l998, color=INK_2, lw=1.2)
    ax.axhline(1000 * target, color=INK_2, lw=0.8)
    outside = funnel["status"].str.contains("99.8").to_numpy()
    ax.scatter(
        funnel.loc[~outside, "autonomous_mi"],
        funnel.loc[~outside, "rate_per_1k_mi"],
        s=60,
        color=SERIES[0],
        zorder=3,
        edgecolor=SURFACE,
        linewidth=2,
        label="Depot",
    )
    if outside.any():
        ax.scatter(
            funnel.loc[outside, "autonomous_mi"],
            funnel.loc[outside, "rate_per_1k_mi"],
            s=60,
            color=STATUS["critical"],
            marker="D",
            zorder=3,
            edgecolor=SURFACE,
            linewidth=2,
            label="Outside 99.8% limits",
        )
    for r in funnel.itertuples(index=False):
        ax.annotate(
            r.depot_id.replace("DEP-", ""),
            (r.autonomous_mi, r.rate_per_1k_mi),
            xytext=(7, 4),
            textcoords="offset points",
            fontsize=9,
            color=INK,
        )
    ax.set_xlabel("Autonomous miles (exposure)")
    ax.set_ylabel("Safety disengagements / 1k mi")
    ax.set_title("Depot funnel plot: which differences are bigger than noise?")
    ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1000:.0f}k")
    ax.legend(loc="upper right")
    return save(fig, path)


def odd_heatmap(odd: pd.DataFrame, path: Path, min_miles: float = 5_000) -> Path:
    """Rate per operating-domain cell; cells with too little exposure are greyed out.

    A cell with 0 events over 1k miles is "no information", not "safe": its exact 95%
    upper bound is ~3.7 per 1k mi, far above every other cell.
    """
    apply_style()
    weather = ["clear", "rain", "fog"]
    tod = ["day", "dusk", "night"]

    def grid(col: str) -> pd.DataFrame:
        return odd.pivot(index="weather", columns="time_of_day", values=col).loc[weather, tod]

    rate, counts, miles = grid("rate_per_1k_mi"), grid("events"), grid("autonomous_mi")
    sparse = miles.to_numpy() < min_miles
    z = np.ma.masked_array(rate.to_numpy(), mask=sparse)
    cmap = LinearSegmentedColormap.from_list("seq_blue", SEQ_BLUE).with_extremes(bad=GRID)
    fig, ax = plt.subplots(figsize=(6.8, 4.4))
    im = ax.imshow(z, cmap=cmap, aspect="auto", vmin=0)
    vmax = float(z.max())
    for i in range(len(weather)):
        for j in range(len(tod)):
            mi = f"{miles.iat[i, j] / 1000:.0f}k mi"
            n = int(counts.iat[i, j])
            if sparse[i, j]:
                text, color = f"insufficient exposure\n{n} events · {mi}", INK_2
            else:
                v = rate.iat[i, j]
                text = f"{v:.2f}\n{n} events · {mi}"
                color = "#ffffff" if v > 0.55 * vmax else INK
            ax.text(j, i, text, ha="center", va="center", fontsize=8.5, color=color)
    ax.set_xticks(range(3), tod)
    ax.set_yticks(range(3), weather)
    ax.grid(False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cb.set_label("Safety disengagements / 1k mi", color=INK_2)
    cb.outline.set_visible(False)
    ax.set_title("Safety disengagement rate by operating domain")
    return save(fig, path)


def vehicle_shrinkage(watch: pd.DataFrame, path: Path, top: int = 15) -> Path:
    apply_style()
    d = watch.sort_values("raw_rate", ascending=False).head(top).iloc[::-1].reset_index(drop=True)
    y = np.arange(len(d))
    fig, ax = plt.subplots(figsize=(8.5, 5.8))
    ax.axvline(d["prior_mean"].iloc[0], color=INK_2, lw=1, label="Fleet rate (prior mean)")
    ax.hlines(y, d["lower"], d["upper"], color=SERIES[0], lw=2, alpha=0.5)
    for i, r in d.iterrows():
        ax.annotate(
            "",
            xy=(r.posterior_mean, i),
            xytext=(r.raw_rate, i),
            arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 1},
        )
    ax.scatter(
        d["raw_rate"],
        y,
        s=45,
        facecolor=SURFACE,
        edgecolor=SERIES[1],
        linewidth=1.8,
        zorder=3,
        label="Raw 28-day rate",
    )
    ok = ~d["flag"].to_numpy()
    ax.scatter(
        d.loc[ok, "posterior_mean"],
        y[ok],
        s=45,
        color=SERIES[0],
        zorder=4,
        label="Shrunk estimate (90% interval)",
    )
    if (~ok).any():
        ax.scatter(
            d.loc[~ok, "posterior_mean"],
            y[~ok],
            s=55,
            color=STATUS["critical"],
            marker="D",
            zorder=4,
            label="Flagged: P(rate > 1.5× fleet) > 0.8",
        )
        for i in np.flatnonzero(~ok):
            ax.annotate(
                f"flagged, P = {d['p_exceeds'].iat[i]:.0%}",
                (d["posterior_mean"].iat[i], y[i]),
                xytext=(0, 9),
                textcoords="offset points",
                ha="center",
                fontsize=8.5,
                color=INK,
            )
    labels = [
        f"{v}  ({m:,.0f} mi)" for v, m in zip(d["vehicle_id"], d["autonomous_mi_28d"], strict=True)
    ]
    ax.set_yticks(y, labels)
    ax.set_ylim(-0.7, len(d) - 0.2)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Interventions / 1k mi, trailing 28 days")
    ax.set_title("Vehicle watchlist: empirical-Bayes shrinkage tames low-mileage noise")
    ax.legend(loc="lower right")
    return save(fig, path)
