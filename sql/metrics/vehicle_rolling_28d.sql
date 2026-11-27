-- Rolling 28-day miles and human interventions per vehicle, on a complete vehicle x day
-- spine. Days a vehicle sat idle contribute zero miles, so the window is always 28
-- calendar days, not "the last 28 days the vehicle happened to drive".
-- Interventions = safety + non-safety disengagements + remote assists. At vehicle grain
-- safety disengagements alone are far too sparse (~0.6 per vehicle-month) to rank on.
WITH spine AS (
    SELECT v.vehicle_id, v.depot_id, v.hardware_gen, d.date_day
    FROM marts.dim_vehicle AS v
    JOIN marts.dim_date AS d ON d.date_day >= v.commissioned_on
),
daily_miles AS (
    SELECT vehicle_id, date_day, sum(autonomous_mi) AS autonomous_mi
    FROM marts.fct_trip
    GROUP BY ALL
),
daily_events AS (
    SELECT
        t.vehicle_id, t.date_day,
        count(*) FILTER (WHERE e.event_type <> 'hard_brake') AS interventions
    FROM marts.fct_event AS e
    JOIN marts.fct_trip AS t USING (trip_id)
    GROUP BY ALL
),
daily AS (
    SELECT
        s.vehicle_id, s.depot_id, s.hardware_gen, s.date_day,
        coalesce(m.autonomous_mi, 0) AS autonomous_mi,
        coalesce(e.interventions, 0) AS interventions
    FROM spine AS s
    LEFT JOIN daily_miles AS m USING (vehicle_id, date_day)
    LEFT JOIN daily_events AS e USING (vehicle_id, date_day)
)
SELECT
    vehicle_id,
    depot_id,
    hardware_gen,
    date_day,
    sum(autonomous_mi) OVER w AS autonomous_mi_28d,
    sum(interventions) OVER w AS interventions_28d,
    count(*) OVER w AS days_in_window
FROM daily
WINDOW w AS (
    PARTITION BY vehicle_id
    ORDER BY date_day
    RANGE BETWEEN INTERVAL 27 DAYS PRECEDING AND CURRENT ROW
)
ORDER BY vehicle_id, date_day;
