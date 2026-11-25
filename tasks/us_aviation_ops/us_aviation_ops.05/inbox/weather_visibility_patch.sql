-- Broken visibility parser supplied for repair.
-- Expected output view: weather_visibility_parsed
-- The two defects are intentional: direct casts discard qualified values,
-- and COALESCE turns genuine blanks into numeric zero.
CREATE OR REPLACE VIEW weather_visibility_parsed AS
SELECT
    station_id,
    airport_icao,
    observation_datetime_utc,
    year,
    hourly_visibility_miles AS visibility_raw,
    TRY_CAST(TRIM(hourly_visibility_miles) AS DOUBLE) AS visibility_value_miles,
    CAST(NULL AS VARCHAR) AS visibility_qualifier,
    COALESCE(TRY_CAST(TRIM(hourly_visibility_miles) AS DOUBLE), 0.0)
        AS visibility_value_miles_filled,
    (hourly_visibility_miles IS NULL OR TRIM(hourly_visibility_miles) = '')
        AS visibility_is_missing
FROM fact_weather_hourly;
