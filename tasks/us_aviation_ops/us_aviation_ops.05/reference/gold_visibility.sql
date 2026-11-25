CREATE OR REPLACE VIEW weather_visibility_parsed AS
WITH cleaned AS (
    SELECT
        station_id,
        airport_icao,
        observation_datetime_utc,
        year,
        hourly_visibility_miles AS visibility_raw,
        NULLIF(TRIM(hourly_visibility_miles), '') AS visibility_text
    FROM fact_weather_hourly
)
SELECT
    station_id,
    airport_icao,
    observation_datetime_utc,
    year,
    visibility_raw,
    TRY_CAST(REGEXP_EXTRACT(visibility_text, '^([0-9]+(?:\.[0-9]+)?)', 1) AS DOUBLE)
        AS visibility_value_miles,
    CASE
        WHEN visibility_text IS NULL THEN NULL
        WHEN REGEXP_MATCHES(visibility_text, '[A-Za-z*]+$')
            THEN REGEXP_EXTRACT(visibility_text, '([A-Za-z*]+)$', 1)
        ELSE NULL
    END AS visibility_qualifier,
    (visibility_text IS NULL) AS visibility_is_missing
FROM cleaned;
