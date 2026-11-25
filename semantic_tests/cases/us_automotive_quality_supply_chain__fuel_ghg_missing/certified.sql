-- Certified metric: average EPA greenhouse-gas score by make (plus an 'ALL' fleet row).
-- Rule: EPA ghgScore = -1 means "Not available"; it is missing, not a score, and is
-- excluded from the numerator and the denominator.
WITH staged AS (
    SELECT
        fuel_vehicle_id,
        TRIM(make)                                       AS make,
        TRY_CAST(TRIM(greenhouse_gas_score) AS DOUBLE)   AS ghg_raw
    FROM fact_fuel_economy_vehicle
),
ghg_clean AS (
    -- documented sentinel: -1 (any negative) = not available -> NULL
    SELECT
        fuel_vehicle_id,
        make,
        CASE WHEN ghg_raw >= 0 THEN ghg_raw ELSE NULL END AS ghg_score
    FROM staged
),
scored AS (
    SELECT make, ghg_score
    FROM ghg_clean
    WHERE ghg_score IS NOT NULL
),
by_make AS (
    SELECT make, AVG(ghg_score) AS value
    FROM scored
    GROUP BY make
),
fleet AS (
    SELECT 'ALL' AS make, AVG(ghg_score) AS value
    FROM scored
)
SELECT make, value FROM by_make
UNION ALL
SELECT make, value FROM fleet
