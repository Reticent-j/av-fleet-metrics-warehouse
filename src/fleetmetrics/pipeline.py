"""End-to-end run: simulate -> warehouse -> checks -> metrics -> figures -> dashboard.

uv run fleetmetrics            # full run, writes data/ and reports/
uv run fleetmetrics --weeks 8  # quick run
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import pandas as pd

from fleetmetrics import analysis, dashboard, figures, stats, warehouse
from fleetmetrics.simulate import SimConfig, write_raw

ROOT = Path(__file__).resolve().parents[2]


def run(data_dir: Path, report_dir: Path, cfg: SimConfig) -> dict:
    raw_dir = data_dir / "raw"
    truth = write_raw(raw_dir, cfg)
    con = warehouse.build(data_dir / "fleet.duckdb", raw_dir)
    checks = warehouse.run_checks(con)  # raises DataQualityError on any violation
    quarantine = warehouse.quarantine_summary(con)

    weekly = warehouse.query(con, "weekly_operating_metrics.sql")
    strata = warehouse.query(con, "exposure_strata.sql")
    rolling = warehouse.query(con, "vehicle_rolling_28d.sql")
    releases = con.execute("SELECT * FROM marts.dim_release ORDER BY release_seq").df()
    con.close()

    fleet = analysis.weekly_fleet(weekly)
    comparison = analysis.release_comparison(strata, truth)
    power = analysis.power_table(strata, cfg.n_weeks)
    funnel = analysis.depot_funnel(strata)
    odd = analysis.odd_rates(strata)
    watch = analysis.vehicle_watchlist(rolling)

    tables = report_dir / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    for name, df in {
        "weekly_fleet": fleet,
        "release_comparison": comparison,
        "power": power,
        "depot_funnel": funnel,
        "odd_rates": odd,
        "vehicle_watchlist": watch,
        "quarantine": quarantine,
    }.items():
        df.to_csv(tables / f"{name}.csv", index=False, float_format="%.6g")

    fig_dir = report_dir / "figures"
    figures.weekly_control_chart(fleet, releases, fig_dir / "weekly_control_chart.png")
    figures.release_ratios(comparison, fig_dir / "release_ratios.png")
    figures.depot_funnel(funnel, fig_dir / "depot_funnel.png")
    figures.odd_heatmap(odd, fig_dir / "odd_heatmap.png")
    figures.vehicle_shrinkage(watch, fig_dir / "vehicle_shrinkage.png")

    total_mi = fleet["autonomous_mi"].sum()
    total_safety = int(fleet["safety_disengagements"].sum())
    rate, lo, hi = stats.poisson_rate_ci(total_safety, total_mi)
    completion = fleet["completed_trips"].sum() / fleet["trips"].sum()
    last = fleet.iloc[-1]
    n_quarantined = int(quarantine["rows"].sum())
    kpis = [
        (
            "Autonomous miles",
            f"{total_mi:,.0f}",
            f"{cfg.n_weeks} weeks, {int(fleet['trips'].sum()):,} trips",
        ),
        (
            "Miles per safety disengagement",
            f"{1 / rate:,.0f}",
            f"95% CI {1 / hi:,.0f}–{1 / lo:,.0f} ({total_safety} events)",
        ),
        ("Trip completion rate", f"{completion:.2%}", "completed / dispatched"),
        (
            "Latest week safety rate",
            f"{last['safety_per_1k_mi']:.2f} /1k mi",
            "control signal" if last["u_signal"] else "in statistical control",
        ),
        ("Records quarantined", f"{n_quarantined}", f"{len(checks)} DQ checks passing"),
    ]
    check_df = pd.DataFrame(
        [
            {"check": c.name, "violations": c.violations, "status": "PASS" if c.passed else "FAIL"}
            for c in checks
        ]
    )
    dashboard.render(
        report_dir / "dashboard.html", kpis, weekly, comparison, funnel, odd, watch, check_df
    )

    summary = {
        "autonomous_miles": round(float(total_mi), 1),
        "trips": int(fleet["trips"].sum()),
        "safety_disengagements": total_safety,
        "miles_per_safety_disengagement": [round(1 / rate), round(1 / hi), round(1 / lo)],
        "trip_completion_rate": round(float(completion), 5),
        "control_chart_signals": int(fleet["u_signal"].sum()),
        "quarantined_records": n_quarantined,
        "dq_checks_passed": sum(c.passed for c in checks),
        "dq_checks_total": len(checks),
        "standardized_ci_covers_truth": f"{int(comparison['std_covers_truth'].sum())}"
        f"/{len(comparison)}",
        "depots_outside_99_8": funnel.loc[
            funnel["status"].str.contains("99.8"), "depot_id"
        ].tolist(),
        "vehicles_flagged": watch.loc[watch["flag"], "vehicle_id"].tolist(),
    }
    (report_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--data-dir", type=Path, default=ROOT / "data")
    p.add_argument("--report-dir", type=Path, default=ROOT / "reports")
    p.add_argument("--weeks", type=int, default=SimConfig.n_weeks)
    p.add_argument("--seed", type=int, default=SimConfig.seed)
    args = p.parse_args(argv)
    cfg = replace(SimConfig(), n_weeks=args.weeks, seed=args.seed)
    summary = run(args.data_dir, args.report_dir, cfg)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
