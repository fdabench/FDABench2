WITH staged AS (
    SELECT
        trim(fuel_vehicle_id)                         AS fuel_vehicle_id,
        trim(model_year)                              AS model_year,
        lower(trim(coalesce(phev_blended, '')))       AS phev_blended_flag
    FROM fact_fuel_economy_vehicle
),
dedup AS (
    SELECT DISTINCT fuel_vehicle_id, model_year, phev_blended_flag
    FROM staged
),
blended AS (
    -- Rule: a blended PHEV is identified solely by phevBlended = true
    -- (gasoline and electricity operate together in charge-depleting mode).
    -- fuel_type text such as 'Electricity' is NOT used.
    SELECT fuel_vehicle_id, model_year
    FROM dedup
    WHERE phev_blended_flag = 'true'
),
years AS (
    SELECT DISTINCT model_year FROM dedup
)
SELECT
    y.model_year,
    CAST(COUNT(b.fuel_vehicle_id) AS DOUBLE) AS value
FROM years y
LEFT JOIN blended b ON b.model_year = y.model_year
GROUP BY y.model_year
ORDER BY y.model_year
