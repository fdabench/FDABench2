WITH staged AS (
    SELECT airport_icao,
           NULLIF(trim(hourly_precipitation_inches), '') AS precip_raw
    FROM fact_weather_hourly
),
classified AS (
    -- NOAA LCD: blank/null = no precipitation observed for the hour -> dry hour, stays in the denominator.
    -- 'T' = trace amount -> a precipitation hour; numeric > 0 -> a precipitation hour.
    SELECT airport_icao,
           CASE WHEN precip_raw = 'T' THEN 1
                WHEN try_cast(precip_raw AS DOUBLE) > 0 THEN 1
                ELSE 0 END AS is_precip_hour
    FROM staged
),
by_airport AS (
    SELECT airport_icao, SUM(is_precip_hour)::DOUBLE / COUNT(*) AS value
    FROM classified
    GROUP BY airport_icao
),
all_airports AS (
    SELECT 'ALL' AS airport_icao, SUM(is_precip_hour)::DOUBLE / COUNT(*) AS value
    FROM classified
)
SELECT airport_icao, value FROM by_airport
UNION ALL
SELECT airport_icao, value FROM all_airports
