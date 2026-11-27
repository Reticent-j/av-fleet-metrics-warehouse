-- Staging: trips.
-- Physically impossible or unattributable trips go to a quarantine table instead of
-- being silently dropped, so the rejection volume is itself a monitorable metric.
CREATE SCHEMA IF NOT EXISTS staging;

CREATE OR REPLACE TABLE staging.trips_deduped AS
SELECT *
FROM raw.trips
QUALIFY row_number() OVER (PARTITION BY trip_id ORDER BY started_at, ended_at) = 1;

CREATE OR REPLACE TABLE staging.trip_rejects AS
SELECT *
FROM (
    SELECT
        t.*,
        CASE
            WHEN v.vehicle_id IS NULL THEN 'unknown_vehicle'
            WHEN t.ended_at <= t.started_at THEN 'non_positive_duration'
            WHEN t.distance_mi <= 0 THEN 'non_positive_distance'
            WHEN t.autonomous_mi < 0 OR t.autonomous_mi > t.distance_mi
                THEN 'autonomous_miles_out_of_range'
            WHEN t.weather NOT IN ('clear', 'rain', 'fog') THEN 'unknown_weather'
            WHEN t.time_of_day NOT IN ('day', 'dusk', 'night') THEN 'unknown_time_of_day'
            WHEN t.status NOT IN ('completed', 'aborted') THEN 'unknown_status'
            WHEN NOT EXISTS (
                SELECT 1
                FROM raw.software_installs AS i
                WHERE i.vehicle_id = t.vehicle_id AND i.installed_at <= t.started_at
            ) THEN 'no_installed_release'
        END AS reject_reason
    FROM staging.trips_deduped AS t
    LEFT JOIN raw.vehicles AS v USING (vehicle_id)
)
WHERE reject_reason IS NOT NULL;

-- The release running on a vehicle is not stamped on the trip upstream; it is derived
-- with an as-of join against the install history (latest install at or before start).
CREATE OR REPLACE TABLE staging.trips AS
SELECT
    t.trip_id,
    t.vehicle_id,
    v.depot_id,
    i.release_id,
    CAST(t.started_at AS DATE) AS date_day,
    t.started_at,
    t.ended_at,
    date_diff('second', t.started_at, t.ended_at) / 60.0 AS duration_min,
    t.distance_mi,
    t.autonomous_mi,
    t.weather,
    t.time_of_day,
    t.status
FROM staging.trips_deduped AS t
JOIN raw.vehicles AS v USING (vehicle_id)
ASOF JOIN raw.software_installs AS i
    ON t.vehicle_id = i.vehicle_id AND t.started_at >= i.installed_at
WHERE t.trip_id NOT IN (SELECT trip_id FROM staging.trip_rejects);
