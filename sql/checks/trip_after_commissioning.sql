-- A vehicle cannot drive before it was commissioned.
SELECT t.trip_id, t.vehicle_id, t.date_day, v.commissioned_on
FROM marts.fct_trip AS t
JOIN marts.dim_vehicle AS v USING (vehicle_id)
WHERE t.date_day < v.commissioned_on;
