-- Marts: a star schema with enforced keys and domain constraints.
--
--            dim_date      dim_release
--                \            /
--   dim_depot -- fct_trip ---+---- dim_vehicle
--                   |
--               fct_event
--
-- Grain
--   fct_trip  : one row per delivery trip (the exposure table: miles live here).
--   fct_event : one row per on-road event, child of exactly one trip.
-- depot_id is snapshotted onto fct_trip (the depot at trip time), so a vehicle transfer
-- never rewrites history.
DROP SCHEMA IF EXISTS marts CASCADE;
CREATE SCHEMA marts;

CREATE TABLE marts.dim_depot (
    depot_id    VARCHAR PRIMARY KEY,
    city        VARCHAR NOT NULL,
    state       VARCHAR NOT NULL CHECK (length(state) = 2),
    opened_on   DATE    NOT NULL
);

CREATE TABLE marts.dim_vehicle (
    vehicle_id      VARCHAR PRIMARY KEY,
    depot_id        VARCHAR NOT NULL REFERENCES marts.dim_depot (depot_id),
    hardware_gen    VARCHAR NOT NULL CHECK (hardware_gen IN ('G2', 'G3')),
    commissioned_on DATE    NOT NULL
);

CREATE TABLE marts.dim_release (
    release_id      VARCHAR PRIMARY KEY,
    released_on     DATE    NOT NULL,
    release_seq     INTEGER NOT NULL UNIQUE,
    previous_release_id VARCHAR
);

CREATE TABLE marts.dim_date (
    date_day     DATE    PRIMARY KEY,
    week_start   DATE    NOT NULL,
    month_start  DATE    NOT NULL,
    iso_year     INTEGER NOT NULL,
    iso_week     INTEGER NOT NULL CHECK (iso_week BETWEEN 1 AND 53),
    day_of_week  INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 7),
    is_weekend   BOOLEAN NOT NULL
);

CREATE TABLE marts.fct_trip (
    trip_id       VARCHAR   PRIMARY KEY,
    vehicle_id    VARCHAR   NOT NULL REFERENCES marts.dim_vehicle (vehicle_id),
    depot_id      VARCHAR   NOT NULL REFERENCES marts.dim_depot (depot_id),
    release_id    VARCHAR   NOT NULL REFERENCES marts.dim_release (release_id),
    date_day      DATE      NOT NULL REFERENCES marts.dim_date (date_day),
    started_at    TIMESTAMP NOT NULL,
    ended_at      TIMESTAMP NOT NULL,
    duration_min  DOUBLE    NOT NULL CHECK (duration_min > 0),
    distance_mi   DOUBLE    NOT NULL CHECK (distance_mi > 0),
    autonomous_mi DOUBLE    NOT NULL CHECK (autonomous_mi >= 0 AND autonomous_mi <= distance_mi),
    weather       VARCHAR   NOT NULL CHECK (weather IN ('clear', 'rain', 'fog')),
    time_of_day   VARCHAR   NOT NULL CHECK (time_of_day IN ('day', 'dusk', 'night')),
    status        VARCHAR   NOT NULL CHECK (status IN ('completed', 'aborted')),
    CHECK (ended_at > started_at)
);

CREATE TABLE marts.fct_event (
    event_id           VARCHAR   PRIMARY KEY,
    trip_id            VARCHAR   NOT NULL REFERENCES marts.fct_trip (trip_id),
    event_type         VARCHAR   NOT NULL CHECK (event_type IN (
        'safety_disengagement', 'nonsafety_disengagement', 'remote_assist', 'hard_brake'
    )),
    is_safety_critical BOOLEAN   NOT NULL,
    occurred_at        TIMESTAMP NOT NULL,
    trip_mile          DOUBLE    NOT NULL CHECK (trip_mile >= 0)
);
