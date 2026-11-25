WITH staged AS (
    SELECT
        airport_icao,
        substr(observation_datetime_utc, 1, 7) AS obs_month,
        trim(hourly_precipitation_inches)      AS precip_raw
    FROM fact_weather_hourly
),
classified AS (
    -- NOAA LCD rule: 'T' = trace precipitation, an event even though non-numeric;
    -- numeric amounts count as events only when > 0. Every observation row is in the denominator.
    SELECT
        airport_icao,
        obs_month,
        CASE WHEN precip_raw = 'T' THEN 1
             WHEN try_cast(precip_raw AS DOUBLE) > 0 THEN 1
             ELSE 0 END AS is_precip_event
    FROM staged
),
by_airport_month AS (
    SELECT airport_icao, obs_month, sum(is_precip_event) AS event_rows, count(*) AS observation_rows
    FROM classified
    GROUP BY airport_icao, obs_month
),
overall AS (
    SELECT 'ALL' AS airport_icao, 'ALL' AS obs_month, sum(event_rows) AS event_rows, sum(observation_rows) AS observation_rows
    FROM by_airport_month
)
SELECT airport_icao, obs_month, event_rows::DOUBLE / observation_rows AS value
FROM (SELECT * FROM by_airport_month UNION ALL SELECT * FROM overall)
