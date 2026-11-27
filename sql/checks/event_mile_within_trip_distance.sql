-- An event's odometer position cannot exceed the trip's distance.
SELECT e.event_id, e.trip_mile, t.distance_mi
FROM marts.fct_event AS e
JOIN marts.fct_trip AS t USING (trip_id)
WHERE e.trip_mile > t.distance_mi;
