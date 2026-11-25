-- Certified metric: distinct SDN entities carrying non-Latin alias representations.
-- Rule: every non-Latin name form is paired with a basic Latin version of the same SDN,
-- so non-Latin alias rows are counted by underlying entity (entity_uid), never per row.
WITH staged_alias AS (
    SELECT
        trim(CAST(entity_uid AS VARCHAR))           AS entity_uid,
        trim(CAST(alias_uid AS VARCHAR))            AS alias_uid,
        trim(coalesce(alias_script, ''))            AS alias_script
    FROM fact_sdn_alias
    WHERE entity_uid IS NOT NULL
),
nonlatin_alias AS (
    -- non-Latin representations only (Latin rows are the base version)
    SELECT entity_uid, alias_script
    FROM staged_alias
    WHERE alias_script <> 'Latin'
),
entity_script AS (
    -- collapse paired / repeated representations to one row per entity and script
    SELECT DISTINCT entity_uid, alias_script FROM nonlatin_alias
),
per_script AS (
    SELECT alias_script, CAST(COUNT(DISTINCT entity_uid) AS DOUBLE) AS value
    FROM entity_script
    GROUP BY alias_script
),
all_scripts AS (
    -- an entity with aliases in several non-Latin scripts counts once overall
    SELECT 'ALL' AS alias_script, CAST(COUNT(DISTINCT entity_uid) AS DOUBLE) AS value
    FROM entity_script
)
SELECT alias_script, value FROM per_script
UNION ALL
SELECT alias_script, value FROM all_scripts
ORDER BY alias_script
