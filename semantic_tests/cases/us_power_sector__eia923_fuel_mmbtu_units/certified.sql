-- Certified metric: annual fuel heat input (MMBtu) by plant state, EIA-923 Schedule 3
-- Rule: fuel quantities are expressed in MMBtu (quantity x average heat content);
-- heterogeneous physical units (tons, barrels, Mcf, MWh) are never summed directly.
WITH staged AS (
    SELECT
        CAST(year AS BIGINT)                                   AS year,
        TRIM("Plant State")                                    AS plant_state,
        energy_source_code,
        "Physical Unit Label"                                  AS physical_unit,
        TRY_CAST(fuel_consumed_units AS DOUBLE)                AS qty_physical_units,   -- NOT additive across fuels
        TRY_CAST(total_fuel_consumption_mmbtu AS DOUBLE)       AS fuel_mmbtu            -- qty x avg heat content
    FROM fact_eia923_fuel_consumption
),
heat_input AS (
    -- '.' sentinels in the MMBtu field fail the cast and contribute nothing
    SELECT year, plant_state, fuel_mmbtu
    FROM staged
    WHERE fuel_mmbtu IS NOT NULL
)
SELECT
    year,
    plant_state,
    SUM(fuel_mmbtu) AS value
FROM heat_input
GROUP BY year, plant_state
