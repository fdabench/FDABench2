WITH stg_entity AS (
    SELECT CAST(entity_uid AS VARCHAR) AS entity_uid,
           CAST(snapshot_date AS DATE) AS snapshot_date,
           COALESCE(NULLIF(LOWER(TRIM(entity_type)), ''), 'unknown') AS entity_type
    FROM fact_sdn_entity
),
stg_designation AS (
    SELECT DISTINCT CAST(entity_uid AS VARCHAR) AS entity_uid,
           TRIM(program_code) AS program_code,
           CAST(snapshot_date AS DATE) AS snapshot_date
    FROM fact_sdn_program_designation
    WHERE program_code IS NOT NULL
),
-- Scope: Venezuela General License 48A, applied to the SDN designees of program VENEZUELA-EO13850.
gl48a_designees AS (
    SELECT d.entity_uid, e.entity_type
    FROM stg_designation d
    JOIN stg_entity e
      ON e.entity_uid = d.entity_uid
     AND e.snapshot_date = d.snapshot_date
    WHERE d.program_code = 'VENEZUELA-EO13850'
),
-- Rule: GL 48A (b)(4) does not authorize "any transaction involving a blocked vessel",
-- so blocked vessels are removed from the license-covered population.
covered_population AS (
    SELECT DISTINCT entity_uid, entity_type
    FROM gl48a_designees
    WHERE entity_type <> 'vessel'
)
SELECT entity_type, CAST(COUNT(DISTINCT entity_uid) AS DOUBLE) AS value
FROM covered_population
GROUP BY entity_type
UNION ALL
SELECT 'ALL' AS entity_type, CAST(COUNT(DISTINCT entity_uid) AS DOUBLE) AS value
FROM covered_population
