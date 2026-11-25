-- Certified metric: SDN blocking population (distinct listed subjects) by entity type, plus an 'ALL' total.
-- Rule: only the SDN list (fact_sdn_entity) is the blocking population; OFAC non-SDN consolidated-list
-- records (fact_consolidated_entity: SSI, CMIC, NS-PLC, MBS, ...) are NOT part of the SDN blocking denominator.
WITH stg_sdn AS (
    SELECT
        TRIM(CAST(entity_uid AS VARCHAR))  AS entity_uid,
        CAST(snapshot_date AS DATE)        AS snapshot_date,
        LOWER(TRIM(entity_type))           AS entity_type,
        source_id
    FROM fact_sdn_entity
    WHERE entity_uid IS NOT NULL
),
current_release AS (
    -- blocking population is measured on the current (latest) SDN release
    SELECT * FROM stg_sdn
    WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM stg_sdn)
),
sdn_blocking_population AS (
    -- SDN list only: no union with non-SDN consolidated-list records; one entity_uid = one subject
    SELECT DISTINCT entity_uid, entity_type
    FROM current_release
),
by_type AS (
    SELECT entity_type, CAST(COUNT(DISTINCT entity_uid) AS DOUBLE) AS value
    FROM sdn_blocking_population
    GROUP BY entity_type
),
total AS (
    SELECT 'ALL' AS entity_type, CAST(COUNT(DISTINCT entity_uid) AS DOUBLE) AS value
    FROM sdn_blocking_population
)
SELECT entity_type, value FROM by_type
UNION ALL
SELECT entity_type, value FROM total
