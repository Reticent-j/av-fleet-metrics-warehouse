from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from fleetmetrics import warehouse


def test_all_data_quality_checks_pass(con):
    results = warehouse.run_checks(con)
    assert len(results) >= 8
    assert all(r.passed for r in results)


def test_quarantine_matches_injected_corruption(con, truth):
    q = warehouse.quarantine_summary(con).set_index(["entity", "reject_reason"])["rows"]
    c = truth["corruption"]
    assert q[("event", "duplicate_delivery")] == c["duplicate_event_rows"]
    assert q[("event", "unknown_trip")] == c["orphan_event_rows"]
    assert q[("trip", "non_positive_duration")] == c["clock_skew_trips"]
    assert q.get(("event", "parent_trip_quarantined"), 0) == c["events_on_clock_skew_trips"]


def test_marts_hold_exactly_the_clean_records(con, truth):
    c = truth["corruption"]
    n_trips = con.execute("SELECT count(*) FROM marts.fct_trip").fetchone()[0]
    n_events = con.execute("SELECT count(*) FROM marts.fct_event").fetchone()[0]
    assert n_trips == truth["clean_counts"]["trips"] - c["clock_skew_trips"]
    assert n_events == truth["clean_counts"]["events"] - c["events_on_clock_skew_trips"]


def test_release_asof_attribution_matches_pandas(con, raw_dir):
    trips = pd.read_csv(raw_dir / "trips.csv", parse_dates=["started_at"])
    installs = pd.read_csv(raw_dir / "software_installs.csv", parse_dates=["installed_at"])
    trips["started_at"] = trips["started_at"].astype("datetime64[ns]")
    installs["installed_at"] = installs["installed_at"].astype("datetime64[ns]")
    expected = pd.merge_asof(
        trips.sort_values("started_at"),
        installs.sort_values("installed_at"),
        left_on="started_at",
        right_on="installed_at",
        by="vehicle_id",
        direction="backward",
    )[["trip_id", "release_id"]]
    got = con.execute("SELECT trip_id, release_id FROM marts.fct_trip").df()
    merged = got.merge(expected, on="trip_id", suffixes=("", "_expected"))
    assert len(merged) == len(got)
    assert (merged["release_id"] == merged["release_id_expected"]).all()


def test_foreign_keys_are_enforced(con):
    with pytest.raises(duckdb.ConstraintException):
        con.execute(
            "INSERT INTO marts.fct_event VALUES "
            "('EVT-TEST', 'TRP-DOES-NOT-EXIST', 'hard_brake', false, now(), 0.1)"
        )


def test_domain_checks_are_enforced(con):
    trip = con.execute("SELECT * FROM marts.fct_trip LIMIT 1").df().iloc[0]
    with pytest.raises(duckdb.ConstraintException):
        con.execute(
            "INSERT INTO marts.fct_trip VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                "TRP-TEST",
                trip.vehicle_id,
                trip.depot_id,
                trip.release_id,
                trip.date_day,
                trip.started_at,
                trip.ended_at,
                10.0,
                -1.0,
                0.0,
                "clear",
                "day",
                "completed",
            ],
        )


def test_weekly_metrics_have_no_fanout(con):
    weekly = warehouse.query(con, "weekly_operating_metrics.sql")
    fleet = weekly[weekly.depot_id == "FLEET"]
    depots = weekly[weekly.depot_id != "FLEET"]
    total_mi = con.execute("SELECT sum(autonomous_mi) FROM marts.fct_trip").fetchone()[0]
    assert fleet["autonomous_mi"].sum() == pytest.approx(total_mi)
    assert depots["autonomous_mi"].sum() == pytest.approx(total_mi)
    events = con.execute(
        "SELECT count(*) FROM marts.fct_event WHERE event_type = 'hard_brake'"
    ).fetchone()[0]
    assert fleet["hard_brakes"].sum() == events
    assert depots["hard_brakes"].sum() == events


def test_exposure_strata_reconcile(con):
    strata = warehouse.query(con, "exposure_strata.sql")
    total_mi = con.execute("SELECT sum(autonomous_mi) FROM marts.fct_trip").fetchone()[0]
    n_safety = con.execute(
        "SELECT count(*) FROM marts.fct_event WHERE event_type = 'safety_disengagement'"
    ).fetchone()[0]
    assert strata["autonomous_mi"].sum() == pytest.approx(total_mi)
    assert strata["safety_disengagements"].sum() == n_safety


def test_rolling_window_is_28_calendar_days(con):
    rolling = warehouse.query(con, "vehicle_rolling_28d.sql")
    assert rolling["days_in_window"].max() == 28
    vid = rolling["vehicle_id"].iloc[0]
    v = rolling[rolling.vehicle_id == vid].reset_index(drop=True)
    daily = con.execute(
        "SELECT date_day, sum(autonomous_mi) AS mi FROM marts.fct_trip "
        "WHERE vehicle_id = ? GROUP BY ALL",
        [vid],
    ).df()
    last = v.date_day.max()
    in_window = (daily.date_day > last - pd.Timedelta(days=28)) & (daily.date_day <= last)
    assert v.autonomous_mi_28d.iloc[-1] == pytest.approx(daily.loc[in_window, "mi"].sum())
