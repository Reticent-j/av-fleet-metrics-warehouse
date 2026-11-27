-- Land raw CSVs with explicit column types. A landing zone never relies on type
-- inference: a column that silently flips from TIMESTAMP to VARCHAR breaks every
-- downstream model without an error.
CREATE SCHEMA IF NOT EXISTS raw;

CREATE OR REPLACE TABLE raw.depots AS
SELECT * FROM read_csv('{raw_dir}/depots.csv', header = true, columns = {
    'depot_id': 'VARCHAR', 'city': 'VARCHAR', 'state': 'VARCHAR', 'opened_on': 'DATE'
});

CREATE OR REPLACE TABLE raw.vehicles AS
SELECT * FROM read_csv('{raw_dir}/vehicles.csv', header = true, columns = {
    'vehicle_id': 'VARCHAR', 'depot_id': 'VARCHAR', 'hardware_gen': 'VARCHAR',
    'commissioned_on': 'DATE'
});

CREATE OR REPLACE TABLE raw.releases AS
SELECT * FROM read_csv('{raw_dir}/releases.csv', header = true, columns = {
    'release_id': 'VARCHAR', 'released_on': 'DATE'
});

CREATE OR REPLACE TABLE raw.software_installs AS
SELECT * FROM read_csv('{raw_dir}/software_installs.csv', header = true, columns = {
    'vehicle_id': 'VARCHAR', 'release_id': 'VARCHAR', 'installed_at': 'TIMESTAMP'
});

CREATE OR REPLACE TABLE raw.trips AS
SELECT * FROM read_csv('{raw_dir}/trips.csv', header = true, columns = {
    'trip_id': 'VARCHAR', 'vehicle_id': 'VARCHAR', 'started_at': 'TIMESTAMP',
    'ended_at': 'TIMESTAMP', 'distance_mi': 'DOUBLE', 'autonomous_mi': 'DOUBLE',
    'weather': 'VARCHAR', 'time_of_day': 'VARCHAR', 'status': 'VARCHAR'
});

CREATE OR REPLACE TABLE raw.events AS
SELECT * FROM read_csv('{raw_dir}/events.csv', header = true, columns = {
    'event_id': 'VARCHAR', 'trip_id': 'VARCHAR', 'event_type': 'VARCHAR',
    'occurred_at': 'TIMESTAMP', 'trip_mile': 'DOUBLE'
});
