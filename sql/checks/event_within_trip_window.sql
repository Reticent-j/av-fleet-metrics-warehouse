-- Every event happens while its parent trip is underway.
SELECT e.event_id, e.occurred_at, t.started_at, t.ended_at
FROM marts.fct_event AS e
JOIN marts.fct_trip AS t USING (trip_id)
WHERE e.occurred_at < t.started_at OR e.occurred_at > t.ended_at;
