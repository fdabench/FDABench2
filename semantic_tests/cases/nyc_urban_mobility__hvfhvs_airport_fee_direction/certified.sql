-- Certified metric: HVFHS modeled airport-fee exposure (USD) by reporting month and HVFHS licensee.
-- Rule (TLC HVFHS data dictionary): $2.50 per trip that picks up OR drops off at LaGuardia, Newark or JFK.
-- Scope: reporting months 2025-01 .. 2025-03 (Q1 2025 filing).
WITH staging AS (
    SELECT report_year_month,
           upper(trim(hvfhs_license_num))     AS hvfhs_license_num,
           CAST(pulocationid AS BIGINT)       AS pu_location_id,
           CAST(dolocationid AS BIGINT)       AS do_location_id
    FROM "output/datasets/trip_event/raw/fhvhv/*.parquet"
    WHERE report_year_month IN ('2025-01', '2025-02', '2025-03')
),
airport_zones AS (
    -- the three airports named in the tariff, resolved through the taxi-zone dimension
    SELECT DISTINCT CAST(LocationID AS BIGINT) AS location_id
    FROM dim_taxi_zone
    WHERE Zone IN ('LaGuardia Airport', 'Newark Airport', 'JFK Airport')
),
fee_rate AS (
    SELECT CAST(2.50 AS DECIMAL(10, 2)) AS airport_fee_usd
),
eligible_trips AS (
    -- direction-agnostic: an airport pickup OR an airport dropoff qualifies; a trip is charged once
    SELECT s.report_year_month, s.hvfhs_license_num
    FROM staging s
    WHERE s.pu_location_id IN (SELECT location_id FROM airport_zones)
       OR s.do_location_id IN (SELECT location_id FROM airport_zones)
),
trip_counts AS (
    SELECT report_year_month, hvfhs_license_num, COUNT(*) AS eligible_trip_count
    FROM eligible_trips
    GROUP BY report_year_month, hvfhs_license_num
)
SELECT t.report_year_month,
       t.hvfhs_license_num,
       CAST(t.eligible_trip_count * r.airport_fee_usd AS DOUBLE) AS value
FROM trip_counts t CROSS JOIN fee_rate r
ORDER BY t.report_year_month, t.hvfhs_license_num
