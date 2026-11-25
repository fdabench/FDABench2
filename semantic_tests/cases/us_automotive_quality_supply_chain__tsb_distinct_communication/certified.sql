-- Certified metric: number of distinct manufacturer communications (TSB/Document ID) per make.
-- Rule: the flat file holds one record per TSB/Document ID per product (Make, Model, Model Year);
-- product/component rows are repeated representations of the same communication, so a
-- communication is counted once per NHTSA ID number, never once per row.
WITH staged AS (
    SELECT
        TRIM(nhtsa_id_number)        AS nhtsa_id_number,
        UPPER(TRIM(make))            AS make
    FROM fact_manufacturer_communication
    WHERE nhtsa_id_number IS NOT NULL
      AND TRIM(nhtsa_id_number) <> ''
),
communication_make AS (
    -- collapse product/component repetitions: one row per communication per make
    SELECT DISTINCT nhtsa_id_number, make
    FROM staged
    WHERE make IS NOT NULL AND make <> ''
),
per_make AS (
    SELECT make, COUNT(DISTINCT nhtsa_id_number) AS value
    FROM communication_make
    GROUP BY make
),
overall AS (
    -- archive total: each communication once, regardless of how many makes/products it covers
    SELECT 'ALL' AS make, COUNT(DISTINCT nhtsa_id_number) AS value
    FROM staged
)
SELECT make, CAST(value AS DOUBLE) AS value FROM per_make
UNION ALL
SELECT make, CAST(value AS DOUBLE) AS value FROM overall
