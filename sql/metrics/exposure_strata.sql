-- Miles and event counts per (release, depot, hardware, weather, time of day) stratum.
-- This is the input for direct standardization: comparing releases on a common
-- operating-domain and fleet mix, so a release that happened to ship into rainy season,
-- a harder depot, or alongside new hardware is not credited or penalized for exposure.
WITH exposure AS (
    SELECT
        t.release_id, t.depot_id, v.hardware_gen, t.weather, t.time_of_day,
        count(*) AS trips,
        sum(t.autonomous_mi) AS autonomous_mi
    FROM marts.fct_trip AS t
    JOIN marts.dim_vehicle AS v USING (vehicle_id)
    GROUP BY ALL
),
events AS (
    SELECT
        t.release_id, t.depot_id, v.hardware_gen, t.weather, t.time_of_day,
        count(*) FILTER (WHERE e.event_type = 'safety_disengagement') AS safety_disengagements,
        count(*) FILTER (WHERE e.event_type = 'nonsafety_disengagement') AS nonsafety_disengagements,
        count(*) FILTER (WHERE e.event_type = 'remote_assist') AS remote_assists,
        count(*) FILTER (WHERE e.event_type = 'hard_brake') AS hard_brakes
    FROM marts.fct_event AS e
    JOIN marts.fct_trip AS t USING (trip_id)
    JOIN marts.dim_vehicle AS v USING (vehicle_id)
    GROUP BY ALL
)
SELECT
    x.*,
    coalesce(e.safety_disengagements, 0) AS safety_disengagements,
    coalesce(e.nonsafety_disengagements, 0) AS nonsafety_disengagements,
    coalesce(e.remote_assists, 0) AS remote_assists,
    coalesce(e.hard_brakes, 0) AS hard_brakes
FROM exposure AS x
LEFT JOIN events AS e USING (release_id, depot_id, hardware_gen, weather, time_of_day)
ORDER BY ALL;
