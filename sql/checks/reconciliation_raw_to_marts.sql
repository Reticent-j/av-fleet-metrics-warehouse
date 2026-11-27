-- Every distinct raw record is accounted for: loaded into marts or quarantined.
WITH counts AS (
    SELECT
        'trips' AS entity,
        (SELECT count(DISTINCT trip_id) FROM raw.trips) AS raw_distinct,
        (SELECT count(*) FROM marts.fct_trip) AS loaded,
        (SELECT count(*) FROM staging.trip_rejects) AS quarantined
    UNION ALL
    SELECT
        'events',
        (SELECT count(DISTINCT event_id) FROM raw.events),
        (SELECT count(*) FROM marts.fct_event),
        (SELECT count(*) FROM staging.event_rejects)
)
SELECT *
FROM counts
WHERE raw_distinct <> loaded + quarantined;
