-- The release attributed to a trip must have shipped on or before the trip date.
SELECT t.trip_id, t.release_id, t.date_day, r.released_on
FROM marts.fct_trip AS t
JOIN marts.dim_release AS r USING (release_id)
WHERE t.date_day < r.released_on;
