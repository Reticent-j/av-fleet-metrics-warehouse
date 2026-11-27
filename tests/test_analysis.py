from __future__ import annotations

import pytest

from fleetmetrics import analysis, warehouse


def test_release_comparison_structure(con, truth):
    strata = warehouse.query(con, "exposure_strata.sql")
    comp = analysis.release_comparison(strata, truth)
    n_releases = strata["release_id"].nunique() - 1
    assert len(comp) == 4 * n_releases
    assert (comp["std_lower"] <= comp["std_ratio"]).all()
    assert (comp["std_ratio"] <= comp["std_upper"]).all()
    assert comp["true_ratio"].notna().all()


def test_watchlist_flags_the_injected_fault_only(con, truth):
    rolling = warehouse.query(con, "vehicle_rolling_28d.sql")
    watch = analysis.vehicle_watchlist(rolling)
    faulty = truth["injected_fault"]["vehicle_id"]
    assert watch.iloc[0]["vehicle_id"] == faulty
    assert watch.loc[watch["flag"], "vehicle_id"].tolist() == [faulty]


def test_depot_funnel_and_odd_tables(con):
    strata = warehouse.query(con, "exposure_strata.sql")
    funnel = analysis.depot_funnel(strata)
    assert set(funnel["status"]) <= {
        "within limits",
        "above 95% limit",
        "above 99.8% limit",
        "below 95% limit",
        "below 99.8% limit",
    }
    assert funnel["events"].sum() == strata["safety_disengagements"].sum()
    odd = analysis.odd_rates(strata)
    assert odd["autonomous_mi"].sum() == pytest.approx(strata["autonomous_mi"].sum())
