-- Certified metric: natural-gas fuel receipts at power plants, in cubic feet,
-- by report year and plant state.
-- Rule (EIA-923 instructions): natural gas receipt QUANTITY is reported in
-- thousands of cubic feet (Mcf); convert to cubic feet by multiplying by 1,000.
WITH staged AS (
    SELECT
        CAST(report_year AS BIGINT)            AS report_year,
        TRIM("Plant State")                    AS plant_state,
        energy_source_code,
        TRY_CAST(QUANTITY AS DOUBLE)           AS quantity_mcf      -- reported unit: Mcf
    FROM fact_eia923_fuel_receipts
),
ng_receipts AS (
    SELECT report_year, plant_state, quantity_mcf
    FROM staged
    WHERE energy_source_code = 'NG'
),
converted AS (
    SELECT report_year, plant_state,
           quantity_mcf * 1000.0 AS quantity_cubic_feet           -- Mcf -> cubic feet
    FROM ng_receipts
)
SELECT report_year AS year,
       plant_state,
       SUM(quantity_cubic_feet) AS value
FROM converted
GROUP BY report_year, plant_state
