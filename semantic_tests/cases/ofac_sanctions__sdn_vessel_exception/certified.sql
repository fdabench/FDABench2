WITH sdn_entity AS (
    -- staging: one row per listed SDN entity per release, normalized entity type
    SELECT DISTINCT
           CAST(entity_uid AS VARCHAR)        AS entity_uid,
           CAST(snapshot_date AS DATE)        AS snapshot_date,
           lower(trim(entity_type))           AS entity_type
    FROM fact_sdn_entity
    WHERE entity_uid IS NOT NULL
),
sdn_designation AS (
    SELECT DISTINCT
           CAST(entity_uid AS VARCHAR)        AS entity_uid,
           CAST(snapshot_date AS DATE)        AS snapshot_date,
           trim(program_code)                 AS program_code
    FROM fact_sdn_program_designation
    WHERE entity_uid IS NOT NULL AND program_code IS NOT NULL
),
ordinary_blocked AS (
    -- RULE: funds transfers referencing a blocked vessel are rejected, not blocked;
    -- vessels are excluded from the ordinary blocked-asset population.
    SELECT *
    FROM sdn_entity
    WHERE entity_type <> 'vessel'
),
by_program AS (
    SELECT o.snapshot_date,
           d.program_code,
           COUNT(DISTINCT o.entity_uid) AS value
    FROM ordinary_blocked o
    JOIN sdn_designation d
      ON d.entity_uid = o.entity_uid
     AND d.snapshot_date = o.snapshot_date
    GROUP BY o.snapshot_date, d.program_code
),
all_programs AS (
    -- entity counted once across programs
    SELECT snapshot_date,
           'ALL' AS program_code,
           COUNT(DISTINCT entity_uid) AS value
    FROM ordinary_blocked
    GROUP BY snapshot_date
)
SELECT snapshot_date, program_code, CAST(value AS DOUBLE) AS value FROM by_program
UNION ALL
SELECT snapshot_date, program_code, CAST(value AS DOUBLE) AS value FROM all_programs
