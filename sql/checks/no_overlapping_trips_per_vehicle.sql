-- A vehicle cannot be on two trips at once.
SELECT trip_id, vehicle_id, started_at, prev_ended_at
FROM (
    SELECT
        trip_id, vehicle_id, started_at,
        lag(ended_at) OVER (PARTITION BY vehicle_id ORDER BY started_at, trip_id) AS prev_ended_at
    FROM marts.fct_trip
)
WHERE started_at < prev_ended_at;
