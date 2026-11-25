-- Certified metric: number of distinct listed subjects on OFAC's Consolidated (non-SDN) Sanctions List,
-- by entity type, for the latest published snapshot.
-- Rule: the Consolidated Sanctions List data files cover ALL named non-SDN list families
-- (SSI, NS-PLC, NS-CMIC, NS-MBS, and the generic CONSOLIDATED code) -- not only list_code = 'CONSOLIDATED'.
WITH staged AS (
    SELECT
        CAST(entity_uid AS VARCHAR)            AS entity_uid,
        CAST(snapshot_date AS DATE)            AS snapshot_date,
        lower(trim(entity_type))               AS entity_type,
        upper(trim(list_code))                 AS list_code
    FROM fact_consolidated_entity
    WHERE entity_uid IS NOT NULL
),
latest_snapshot AS (
    SELECT max(snapshot_date) AS snapshot_date FROM staged
),
consolidated_scope AS (
    -- Scope rule: keep every list family present in the consolidated files; no list_code filter.
    SELECT s.*
    FROM staged s
    JOIN latest_snapshot l USING (snapshot_date)
    WHERE s.list_code IS NOT NULL
),
by_type AS (
    SELECT entity_type, COUNT(DISTINCT entity_uid) AS value
    FROM consolidated_scope
    GROUP BY entity_type
),
all_types AS (
    SELECT 'ALL' AS entity_type, COUNT(DISTINCT entity_uid) AS value
    FROM consolidated_scope
)
SELECT entity_type, CAST(value AS DOUBLE) AS value FROM by_type
UNION ALL
SELECT entity_type, CAST(value AS DOUBLE) AS value FROM all_types
