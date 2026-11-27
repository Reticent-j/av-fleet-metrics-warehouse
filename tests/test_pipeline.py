from __future__ import annotations

import json
from dataclasses import replace

from fleetmetrics.pipeline import run
from fleetmetrics.simulate import SimConfig, generate


def test_pipeline_end_to_end(tmp_path):
    cfg = replace(SimConfig(), n_weeks=6, fault_start_week=1)
    summary = run(tmp_path / "data", tmp_path / "reports", cfg)
    assert summary["dq_checks_passed"] == summary["dq_checks_total"]
    reports = tmp_path / "reports"
    for name in [
        "weekly_control_chart",
        "release_ratios",
        "depot_funnel",
        "odd_heatmap",
        "vehicle_shrinkage",
    ]:
        assert (reports / "figures" / f"{name}.png").stat().st_size > 10_000
    html = (reports / "dashboard.html").read_text(encoding="utf-8")
    assert "plotly" in html and "Data-quality checks" in html
    assert json.loads((reports / "summary.json").read_text())["trips"] > 0


def test_simulation_is_deterministic():
    cfg = replace(SimConfig(), n_weeks=2)
    a, b = generate(cfg), generate(cfg)
    for name in a:
        assert a[name].equals(b[name]), name
