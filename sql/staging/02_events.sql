-- Staging: events.
-- Ingestion retries re-deliver identical rows, so dedupe on the natural key first.
CREATE OR REPLACE TABLE staging.events_deduped AS
SELECT *
FROM raw.events
QUALIFY row_number() OVER (PARTITION BY event_id ORDER BY occurred_at, trip_id) = 1;

-- An event must belong to a valid (non-quarantined) trip and fall inside its window.
CREATE OR REPLACE TABLE staging.event_rejects AS
SELECT *
FROM (
    SELECT
        e.*,
        CASE
            WHEN t.trip_id IS NULL AND e.trip_id IN (SELECT trip_id FROM staging.trip_rejects)
                THEN 'parent_trip_quarantined'
            WHEN t.trip_id IS NULL THEN 'unknown_trip'
            WHEN e.event_type NOT IN (
                'safety_disengagement', 'nonsafety_disengagement', 'remote_assist', 'hard_brake'
            ) THEN 'unknown_event_type'
            WHEN e.occurred_at < t.started_at OR e.occurred_at > t.ended_at
                THEN 'outside_trip_window'
            WHEN e.trip_mile < 0 OR e.trip_mile > t.distance_mi THEN 'trip_mile_out_of_range'
        END AS reject_reason
    FROM staging.events_deduped AS e
    LEFT JOIN staging.trips AS t USING (trip_id)
)
WHERE reject_reason IS NOT NULL;

CREATE OR REPLACE TABLE staging.events AS
SELECT
    e.event_id,
    e.trip_id,
    e.event_type,
    e.event_type = 'safety_disengagement' AS is_safety_critical,
    e.occurred_at,
    e.trip_mile
FROM staging.events_deduped AS e
WHERE e.event_id NOT IN (SELECT event_id FROM staging.event_rejects);
