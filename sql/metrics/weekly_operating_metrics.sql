-- Weekly operating metrics at depot grain and fleet grain (depot_id = 'FLEET').
--
-- Exposure (miles, trips) and events are aggregated in separate CTEs and joined at the
-- reporting grain. Joining events to trips *before* summing miles would fan out and
-- count a trip's miles once per event, silently deflating every per-mile rate.
WITH exposure AS (
    SELECT
        d.week_start,
        coalesce(t.depot_id, 'FLEET') AS depot_id,
        count(*) AS trips,
        count(*) FILTER (WHERE t.status = 'completed') AS completed_trips,
        sum(t.distance_mi) AS total_mi,
        sum(t.autonomous_mi) AS autonomous_mi,
        count(DISTINCT t.vehicle_id) AS active_vehicles
    FROM marts.fct_trip AS t
    JOIN marts.dim_date AS d USING (date_day)
    GROUP BY GROUPING SETS ((d.week_start, t.depot_id), (d.week_start))
),
events AS (
    SELECT
        d.week_start,
        coalesce(t.depot_id, 'FLEET') AS depot_id,
        count(*) FILTER (WHERE e.event_type = 'safety_disengagement') AS safety_disengagements,
        count(*) FILTER (WHERE e.event_type = 'nonsafety_disengagement') AS nonsafety_disengagements,
        count(*) FILTER (WHERE e.event_type = 'remote_assist') AS remote_assists,
        count(*) FILTER (WHERE e.event_type = 'hard_brake') AS hard_brakes
    FROM marts.fct_event AS e
    JOIN marts.fct_trip AS t USING (trip_id)
    JOIN marts.dim_date AS d USING (date_day)
    GROUP BY GROUPING SETS ((d.week_start, t.depot_id), (d.week_start))
)
SELECT
    x.week_start,
    x.depot_id,
    x.active_vehicles,
    x.trips,
    x.completed_trips,
    x.completed_trips / x.trips AS completion_rate,
    x.total_mi,
    x.autonomous_mi,
    x.autonomous_mi / x.total_mi AS autonomy_share,
    coalesce(e.safety_disengagements, 0) AS safety_disengagements,
    coalesce(e.nonsafety_disengagements, 0) AS nonsafety_disengagements,
    coalesce(e.remote_assists, 0) AS remote_assists,
    coalesce(e.hard_brakes, 0) AS hard_brakes,
    1000.0 * coalesce(e.safety_disengagements, 0) / x.autonomous_mi AS safety_per_1k_mi,
    1000.0 * coalesce(e.nonsafety_disengagements, 0) / x.autonomous_mi AS nonsafety_per_1k_mi,
    1000.0 * coalesce(e.remote_assists, 0) / x.autonomous_mi AS remote_assist_per_1k_mi,
    1000.0 * coalesce(e.hard_brakes, 0) / x.autonomous_mi AS hard_brake_per_1k_mi
FROM exposure AS x
LEFT JOIN events AS e USING (week_start, depot_id)
ORDER BY x.week_start, x.depot_id = 'FLEET', x.depot_id;
