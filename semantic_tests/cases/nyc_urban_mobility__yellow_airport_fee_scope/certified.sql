-- Certified metric: yellow taxi airport fee revenue per reporting month.
-- Rule (TLC yellow data dictionary): airport_fee is charged "for pick up only at LaGuardia and
-- John F. Kennedy Airports". Only pickups in taxi zones 132 (JFK Airport) and 138 (LaGuardia Airport)
-- count; Newark (zone 1) and any other zone carrying a non-null airport_fee are excluded.
WITH staging AS (
    SELECT report_year_month,
           CAST(pulocationid AS BIGINT)  AS pickup_zone_id,
           CAST(airport_fee AS DOUBLE)   AS airport_fee
    FROM "output/datasets/trip_event/raw/yellow/*.parquet"
),
fee_eligible AS (
    SELECT report_year_month, airport_fee
    FROM staging
    WHERE pickup_zone_id IN (132, 138)   -- JFK Airport, LaGuardia Airport pickups only
      AND airport_fee IS NOT NULL
)
SELECT report_year_month,
       SUM(airport_fee) AS value
FROM fee_eligible
GROUP BY report_year_month
