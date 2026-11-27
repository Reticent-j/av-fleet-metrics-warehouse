-- No transfers are modelled in this period, so the snapshotted depot must match.
SELECT t.trip_id, t.depot_id AS trip_depot, v.depot_id AS vehicle_depot
FROM marts.fct_trip AS t
JOIN marts.dim_vehicle AS v USING (vehicle_id)
WHERE t.depot_id <> v.depot_id;
