"""Synthetic operational data for an autonomous delivery fleet.

The generator writes the *raw* tables an ingestion job would land in a warehouse:
depots, vehicles, software releases, per-vehicle software installs, trips, and on-road
events. Event counts are drawn from a known multiplicative Poisson model, so every
downstream metric can be checked against ground truth (written to ``truth.json``).

A small, documented share of raw records is deliberately corrupted to exercise the
data-quality layer:

* duplicated event rows (ingestion retries; same ``event_id``)
* orphan events whose ``trip_id`` never arrived
* trips whose ``ended_at`` precedes ``started_at`` (clock skew)

Nothing here is real fleet data; the depots are real city names used as labels only.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

EVENT_TYPES: tuple[str, ...] = (
    "safety_disengagement",
    "nonsafety_disengagement",
    "remote_assist",
    "hard_brake",
)

# Event rate per autonomous mile at reference conditions:
# difficulty 1.0, clear weather, daytime, G2 hardware, baseline release R2026.01.
BASE_RATE_PER_MILE: dict[str, float] = {
    "safety_disengagement": 1 / 2_000,
    "nonsafety_disengagement": 1 / 250,
    "remote_assist": 1 / 110,
    "hard_brake": 1 / 45,
}
WEATHER_MULT: dict[str, float] = {"clear": 1.0, "rain": 1.6, "fog": 1.35}
TOD_MULT: dict[str, float] = {"day": 1.0, "dusk": 1.2, "night": 1.4}
HW_MULT: dict[str, float] = {"G2": 1.0, "G3": 0.85}

DEPOTS: list[dict] = [
    {
        "depot_id": "DEP-HOU",
        "city": "Houston",
        "state": "TX",
        "difficulty": 1.00,
        "rain_prob": 0.16,
        "opened_on": "2025-03-01",
        "n_vehicles": 14,
        "g3_share": 0.3,
    },
    {
        "depot_id": "DEP-MTV",
        "city": "Mountain View",
        "state": "CA",
        "difficulty": 0.80,
        "rain_prob": 0.10,
        "opened_on": "2024-09-01",
        "n_vehicles": 12,
        "g3_share": 0.5,
    },
    {
        "depot_id": "DEP-PHX",
        "city": "Phoenix",
        "state": "AZ",
        "difficulty": 0.85,
        "rain_prob": 0.04,
        "opened_on": "2025-05-01",
        "n_vehicles": 10,
        "g3_share": 0.3,
    },
    {
        "depot_id": "DEP-DAL",
        "city": "Dallas",
        "state": "TX",
        "difficulty": 1.05,
        "rain_prob": 0.13,
        "opened_on": "2025-08-01",
        "n_vehicles": 10,
        "g3_share": 0.2,
    },
    {
        "depot_id": "DEP-ATL",
        "city": "Atlanta",
        "state": "GA",
        "difficulty": 1.30,
        "rain_prob": 0.20,
        "opened_on": "2025-10-01",
        "n_vehicles": 8,
        "g3_share": 0.2,
    },
    # Opens mid-period with an all-G3 fleet: a composition shift metrics must survive.
    {
        "depot_id": "DEP-SEA",
        "city": "Seattle",
        "state": "WA",
        "difficulty": 1.10,
        "rain_prob": 0.32,
        "opened_on": "2026-03-02",
        "n_vehicles": 8,
        "g3_share": 1.0,
    },
]

# Multipliers are relative to the baseline release R2026.01 and specific to each event
# type. R2026.03 improves safety but regresses non-safety disengagements: a trade-off
# that a single headline metric would hide.
RELEASES: list[dict] = [
    {
        "release_id": "R2026.01",
        "released_on": "2025-12-15",
        "mult": {
            "safety_disengagement": 1.00,
            "nonsafety_disengagement": 1.00,
            "remote_assist": 1.00,
            "hard_brake": 1.00,
        },
    },
    {
        "release_id": "R2026.02",
        "released_on": "2026-02-16",
        "mult": {
            "safety_disengagement": 0.90,
            "nonsafety_disengagement": 0.95,
            "remote_assist": 0.90,
            "hard_brake": 1.00,
        },
    },
    {
        "release_id": "R2026.03",
        "released_on": "2026-04-06",
        "mult": {
            "safety_disengagement": 0.85,
            "nonsafety_disengagement": 1.25,
            "remote_assist": 1.05,
            "hard_brake": 0.95,
        },
    },
    {
        "release_id": "R2026.04",
        "released_on": "2026-05-18",
        "mult": {
            "safety_disengagement": 0.65,
            "nonsafety_disengagement": 0.90,
            "remote_assist": 0.80,
            "hard_brake": 0.90,
        },
    },
]


@dataclass(frozen=True)
class SimConfig:
    seed: int = 20260105
    start_date: str = "2026-01-05"  # a Monday
    n_weeks: int = 26
    trips_per_vehicle_day: float = 7.5
    availability_weekday: float = 0.93
    availability_weekend: float = 0.80
    fog_prob: float = 0.03
    vehicle_frailty_shape: float = 25.0  # gamma shape; mean-1 vehicle random effect
    rollout_lag_shape: float = 2.0  # gamma(shape, scale) days from release to install
    rollout_lag_scale: float = 2.5
    dup_event_rate: float = 0.005
    n_orphan_events: int = 25
    n_clock_skew_trips: int = 15
    # One vehicle develops a sensor fault: from this week on, its non-safety
    # disengagement and remote-assist rates are multiplied (a "lemon" to detect).
    faulty_vehicle: str = "VEH-HOU-03"
    fault_start_week: int = 20
    fault_multiplier: float = 3.0


def _vehicles(rng: np.random.Generator, start: pd.Timestamp) -> pd.DataFrame:
    rows = []
    for depot in DEPOTS:
        opened = pd.Timestamp(depot["opened_on"])
        n = depot["n_vehicles"]
        n_g3 = round(n * depot["g3_share"])
        hw = np.array(["G3"] * n_g3 + ["G2"] * (n - n_g3))
        rng.shuffle(hw)
        for i in range(n):
            if opened >= start:
                # New depot: vehicles arrive over its first two weeks.
                commissioned = opened + pd.Timedelta(days=int(rng.integers(0, 14)))
            elif hw[i] == "G3" and rng.random() < 0.35:
                # Some G3 vehicles join existing depots during the period (fleet growth).
                commissioned = start + pd.Timedelta(days=int(rng.integers(14, 120)))
            else:
                commissioned = opened + pd.Timedelta(days=int(rng.integers(0, 60)))
            rows.append(
                {
                    "vehicle_id": f"VEH-{depot['depot_id'][4:]}-{i + 1:02d}",
                    "depot_id": depot["depot_id"],
                    "hardware_gen": str(hw[i]),
                    "commissioned_on": commissioned.normalize(),
                }
            )
    return pd.DataFrame(rows)


def _installs(rng: np.random.Generator, vehicles: pd.DataFrame, cfg: SimConfig) -> pd.DataFrame:
    """Each vehicle installs every release after a random rollout lag (overnight)."""
    rel = pd.DataFrame(RELEASES)[["release_id", "released_on"]]
    rel["released_on"] = pd.to_datetime(rel["released_on"])
    rows = []
    for v in vehicles.itertuples(index=False):
        commissioned = pd.Timestamp(v.commissioned_on)
        available = rel[rel["released_on"] <= commissioned]
        if len(available):
            # Enters service on the newest release already available.
            rows.append((v.vehicle_id, available.iloc[-1]["release_id"], commissioned))
            later = rel[rel["released_on"] > commissioned]
        else:
            # Commissioned on a legacy build (out of scope); the baseline release is
            # force-installed on its release date, before the analysis window opens.
            base = rel.iloc[0]
            rows.append((v.vehicle_id, base["release_id"], base["released_on"]))
            later = rel.iloc[1:]
        for r in later.itertuples(index=False):
            lag = rng.gamma(cfg.rollout_lag_shape, cfg.rollout_lag_scale)
            day = (r.released_on + pd.Timedelta(days=float(lag))).normalize()
            installed_at = day + pd.Timedelta(minutes=int(rng.integers(120, 300)))  # 02:00-05:00
            rows.append((v.vehicle_id, r.release_id, installed_at))
    out = pd.DataFrame(rows, columns=["vehicle_id", "release_id", "installed_at"])
    return out.sort_values(["vehicle_id", "installed_at"]).reset_index(drop=True)


def _weather(rng: np.random.Generator, days: pd.DatetimeIndex, cfg: SimConfig) -> pd.DataFrame:
    rows = []
    # Mild seasonality: wetter in early spring (peak ~ day 60 of the year).
    season = 1 + 0.5 * np.cos(2 * np.pi * (days.day_of_year.to_numpy() - 60) / 365)
    for depot in DEPOTS:
        p_rain = np.clip(depot["rain_prob"] * season, 0, 0.9)
        u = rng.random(len(days))
        weather = np.where(u < p_rain, "rain", np.where(u < p_rain + cfg.fog_prob, "fog", "clear"))
        rows.append(pd.DataFrame({"depot_id": depot["depot_id"], "date": days, "weather": weather}))
    return pd.concat(rows, ignore_index=True)


def generate(cfg: SimConfig | None = None) -> dict[str, pd.DataFrame]:
    """Return raw tables keyed by name (plus ``_truth`` metadata in ``.attrs``)."""
    cfg = cfg or SimConfig()
    rng = np.random.default_rng(cfg.seed)
    start = pd.Timestamp(cfg.start_date)
    days = pd.date_range(start, periods=cfg.n_weeks * 7, freq="D")

    depots = pd.DataFrame(DEPOTS)
    depots["opened_on"] = pd.to_datetime(depots["opened_on"])
    vehicles = _vehicles(rng, start)
    installs = _installs(rng, vehicles, cfg)
    weather = _weather(rng, days, cfg)
    frailty = pd.Series(
        rng.gamma(cfg.vehicle_frailty_shape, 1 / cfg.vehicle_frailty_shape, len(vehicles)),
        index=vehicles["vehicle_id"],
    )

    # ---- vehicle-days in service ------------------------------------------------------
    vd = vehicles.merge(pd.DataFrame({"date": days}), how="cross")
    vd = vd[vd["commissioned_on"] <= vd["date"]]
    p_avail = np.where(
        vd["date"].dt.day_of_week >= 5, cfg.availability_weekend, cfg.availability_weekday
    )
    vd = vd[rng.random(len(vd)) < p_avail].reset_index(drop=True)
    vd = vd.merge(weather, on=["depot_id", "date"], how="left")
    n_trips = rng.poisson(cfg.trips_per_vehicle_day, len(vd))

    # ---- trips ---------------------------------------------------------------------
    # Trips run back-to-back within a shift (early 07:00 or late 12:00 start), separated
    # by loading gaps, so a vehicle is never on two trips at once. Service ends at 23:00.
    shift_start_s = np.where(rng.random(len(vd)) < 0.6, 7 * 3600, 12 * 3600) + rng.integers(
        0, 90 * 60, len(vd)
    )
    trips = vd.loc[vd.index.repeat(n_trips)].reset_index(names="vd_idx")
    n = len(trips)
    trips["distance_mi"] = np.round(0.5 + rng.gamma(4.0, 1.6, n), 3)
    speed_mph = np.clip(rng.normal(19, 3, n), 8, 35)
    dwell_min = rng.gamma(2.0, 2.0, n)
    duration_s = np.round((trips["distance_mi"].to_numpy() / speed_mph * 60 + dwell_min) * 60)
    gap_s = np.round(rng.gamma(2.0, 20 * 60, n))  # mean 40 min between trips
    block = pd.Series(duration_s + gap_s)
    offset_s = (
        shift_start_s[trips["vd_idx"].to_numpy()]
        + (block.groupby(trips["vd_idx"]).cumsum() - block).to_numpy()
    )
    trips["started_at"] = trips["date"] + pd.to_timedelta(offset_s, unit="s")
    trips["ended_at"] = trips["started_at"] + pd.to_timedelta(duration_s, unit="s")
    trips = trips[offset_s < 23 * 3600].copy()
    hour = trips["started_at"].dt.hour.to_numpy()
    trips["time_of_day"] = np.select([hour < 17, hour < 19], ["day", "dusk"], "night")
    trips["autonomous_mi"] = np.round(trips["distance_mi"] * rng.beta(30, 1.5, len(trips)), 3)
    trips = trips.drop(columns="vd_idx").sort_values(["started_at", "vehicle_id"])
    trips = trips.reset_index(drop=True)
    trips["trip_id"] = [f"TRP-{i:07d}" for i in range(1, len(trips) + 1)]

    # Release active at trip start (as-of join on the install history).
    trips["started_at"] = trips["started_at"].astype("datetime64[ns]")
    trips["ended_at"] = trips["ended_at"].astype("datetime64[ns]")
    installs["installed_at"] = installs["installed_at"].astype("datetime64[ns]")
    trips = pd.merge_asof(
        trips.sort_values("started_at"),
        installs.sort_values("installed_at"),
        left_on="started_at",
        right_on="installed_at",
        by="vehicle_id",
        direction="backward",
    )
    if trips["release_id"].isna().any():  # pragma: no cover - guarded by construction
        raise RuntimeError("trip without an installed release")

    # ---- events --------------------------------------------------------------------
    depot_diff = depots.set_index("depot_id")["difficulty"]
    rel_mult = {r["release_id"]: r["mult"] for r in RELEASES}
    common = (
        trips["depot_id"].map(depot_diff).to_numpy()
        * trips["weather"].map(WEATHER_MULT).to_numpy()
        * trips["time_of_day"].map(TOD_MULT).to_numpy()
        * trips["hardware_gen"].map(HW_MULT).to_numpy()
        * trips["vehicle_id"].map(frailty).to_numpy()
        * trips["autonomous_mi"].to_numpy()
    )
    fault_start = start + pd.Timedelta(weeks=cfg.fault_start_week)
    faulty = (
        (trips["vehicle_id"] == cfg.faulty_vehicle) & (trips["started_at"] >= fault_start)
    ).to_numpy()
    event_frames = []
    safety_count = np.zeros(len(trips), dtype=int)
    for etype in EVENT_TYPES:
        mult = trips["release_id"].map(lambda r, e=etype: rel_mult[r][e]).to_numpy()
        lam = BASE_RATE_PER_MILE[etype] * mult * common
        if etype in ("nonsafety_disengagement", "remote_assist"):
            lam = np.where(faulty, lam * cfg.fault_multiplier, lam)
        k = rng.poisson(lam)
        if etype == "safety_disengagement":
            safety_count = k
        idx = np.repeat(np.arange(len(trips)), k)
        if len(idx) == 0:
            continue
        frac = rng.random(len(idx))
        t = trips.iloc[idx]
        event_frames.append(
            pd.DataFrame(
                {
                    "trip_id": t["trip_id"].to_numpy(),
                    "event_type": etype,
                    "trip_mile": np.round(frac * t["distance_mi"].to_numpy(), 3),
                    "occurred_at": (t["started_at"] + (t["ended_at"] - t["started_at"]) * frac)
                    .dt.floor("s")
                    .to_numpy(),
                }
            )
        )
    events = pd.concat(event_frames, ignore_index=True).sort_values("occurred_at")
    events["event_id"] = [f"EVT-{i:07d}" for i in range(1, len(events) + 1)]
    events = events.reset_index(drop=True)

    # A safety disengagement aborts the delivery half the time; 1% baseline abort rate.
    p_abort = np.where(safety_count > 0, 0.5, 0.01)
    trips["status"] = np.where(rng.random(len(trips)) < p_abort, "aborted", "completed")

    # ---- raw-layer corruption --------------------------------------------------------
    dup = events.sample(frac=cfg.dup_event_rate, random_state=cfg.seed)
    orphan_src = events.sample(n=cfg.n_orphan_events, random_state=cfg.seed + 1).copy()
    orphan_src["trip_id"] = [f"TRP-X{i:06d}" for i in range(len(orphan_src))]
    orphan_src["event_id"] = [f"EVT-X{i:06d}" for i in range(len(orphan_src))]
    raw_events = pd.concat([events, dup, orphan_src], ignore_index=True)
    raw_events = raw_events.sample(frac=1.0, random_state=cfg.seed + 2).reset_index(drop=True)

    raw_trips = trips.copy()
    skew_idx = raw_trips.sample(n=cfg.n_clock_skew_trips, random_state=cfg.seed + 3).index
    raw_trips.loc[skew_idx, "ended_at"] = raw_trips.loc[skew_idx, "started_at"] - pd.Timedelta(
        minutes=5
    )

    trip_cols = [
        "trip_id",
        "vehicle_id",
        "started_at",
        "ended_at",
        "distance_mi",
        "autonomous_mi",
        "weather",
        "time_of_day",
        "status",
    ]
    event_cols = ["event_id", "trip_id", "event_type", "occurred_at", "trip_mile"]
    releases = pd.DataFrame(
        [{"release_id": r["release_id"], "released_on": r["released_on"]} for r in RELEASES]
    )

    truth = {
        "config": asdict(cfg),
        "base_rate_per_mile": BASE_RATE_PER_MILE,
        "weather_mult": WEATHER_MULT,
        "tod_mult": TOD_MULT,
        "hw_mult": HW_MULT,
        "depot_difficulty": depot_diff.to_dict(),
        "release_mult": rel_mult,
        "injected_fault": {
            "vehicle_id": cfg.faulty_vehicle,
            "from": str(fault_start.date()),
            "multiplier": cfg.fault_multiplier,
            "event_types": ["nonsafety_disengagement", "remote_assist"],
        },
        "corruption": {
            "duplicate_event_rows": len(dup),
            "orphan_event_rows": len(orphan_src),
            "clock_skew_trips": len(skew_idx),
            "events_on_clock_skew_trips": int(
                events["trip_id"].isin(raw_trips.loc[skew_idx, "trip_id"]).sum()
            ),
        },
        "clean_counts": {"trips": len(trips), "events": len(events)},
    }
    # Operational tables only: simulation parameters (difficulty, rain_prob) stay in truth.
    depots_out = depots[["depot_id", "city", "state", "opened_on"]].copy()
    depots_out["opened_on"] = depots_out["opened_on"].dt.date
    vehicles_out = vehicles.copy()
    vehicles_out["commissioned_on"] = vehicles_out["commissioned_on"].dt.date
    tables = {
        "depots": depots_out,
        "vehicles": vehicles_out,
        "releases": releases,
        "software_installs": installs,
        "trips": raw_trips[trip_cols].sort_values("trip_id").reset_index(drop=True),
        "events": raw_events[event_cols],
    }
    tables["depots"].attrs["truth"] = truth
    return tables


def write_raw(out_dir: Path, cfg: SimConfig | None = None) -> dict:
    """Write raw CSVs (the landing zone) and ``truth.json``; return the truth dict."""
    tables = generate(cfg)
    truth = tables["depots"].attrs["truth"]
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out_dir / f"{name}.csv", index=False, date_format="%Y-%m-%d %H:%M:%S")
    (out_dir / "truth.json").write_text(json.dumps(truth, indent=2, default=str))
    return truth
