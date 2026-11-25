-- Certified metric: SDN population (distinct listed subjects) by sanctions program, latest SDN release.
-- Rule: the SDN population covers ALL listed subject types (individuals, entities/groups, vessels, aircraft),
-- not only corporate entities.
WITH stg_sdn AS (
    SELECT trim(entity_uid) AS entity_uid,
           snapshot_date,
           lower(trim(entity_type)) AS entity_type
    FROM fact_sdn_entity
    WHERE entity_uid IS NOT NULL
),
latest_release AS (
    SELECT max(snapshot_date) AS snapshot_date FROM stg_sdn
),
sdn_population AS (
    -- all subject types are in scope: no entity_type filter
    SELECT DISTINCT s.entity_uid, s.snapshot_date
    FROM stg_sdn s
    JOIN latest_release r USING (snapshot_date)
),
stg_designation AS (
    SELECT DISTINCT trim(entity_uid) AS entity_uid, trim(program_code) AS program_code, snapshot_date
    FROM fact_sdn_program_designation
    WHERE program_code IS NOT NULL
),
by_program AS (
    SELECT d.program_code, count(DISTINCT p.entity_uid) AS value
    FROM sdn_population p
    JOIN stg_designation d ON d.entity_uid = p.entity_uid AND d.snapshot_date = p.snapshot_date
    GROUP BY d.program_code
),
total AS (
    SELECT 'ALL' AS program_code, count(DISTINCT entity_uid) AS value FROM sdn_population
)
SELECT program_code, CAST(value AS DOUBLE) AS value FROM by_program
UNION ALL
SELECT program_code, CAST(value AS DOUBLE) AS value FROM total
