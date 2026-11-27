-- Load marts in dependency order (dimensions before facts) so every FK is checked.
INSERT INTO marts.dim_depot
SELECT depot_id, city, state, opened_on
FROM raw.depots;

INSERT INTO marts.dim_vehicle
SELECT vehicle_id, depot_id, hardware_gen, commissioned_on
FROM raw.vehicles;

INSERT INTO marts.dim_release
SELECT
    release_id,
    released_on,
    row_number() OVER (ORDER BY released_on, release_id) AS release_seq,
    lag(release_id) OVER (ORDER BY released_on, release_id) AS previous_release_id
FROM raw.releases;

-- Date spine covering every trip day (no gaps, so empty days still appear in rollups).
INSERT INTO marts.dim_date
SELECT
    d AS date_day,
    date_trunc('week', d)::DATE AS week_start,
    date_trunc('month', d)::DATE AS month_start,
    isoyear(d) AS iso_year,
    week(d) AS iso_week,
    isodow(d) AS day_of_week,
    isodow(d) >= 6 AS is_weekend
FROM (
    SELECT unnest(generate_series(min(date_day), max(date_day), INTERVAL 1 DAY))::DATE AS d
    FROM staging.trips
);

INSERT INTO marts.fct_trip
SELECT
    trip_id, vehicle_id, depot_id, release_id, date_day, started_at, ended_at,
    duration_min, distance_mi, autonomous_mi, weather, time_of_day, status
FROM staging.trips;

INSERT INTO marts.fct_event
SELECT event_id, trip_id, event_type, is_safety_critical, occurred_at, trip_mile
FROM staging.events;
