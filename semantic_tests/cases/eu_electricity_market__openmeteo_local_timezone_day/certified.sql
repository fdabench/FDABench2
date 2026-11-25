WITH staged AS (
    -- staging: parse the ISO-8601 UTC string into an absolute instant; keep valid readings only
    SELECT
        weather_station_id,
        CAST(ts_utc AS TIMESTAMPTZ) AS ts_instant,
        CAST(temperature_2m AS DOUBLE) AS temperature_c
    FROM openmeteo_de
    WHERE ts_utc IS NOT NULL
      AND temperature_2m IS NOT NULL
),
hourly AS (
    -- one reconciled reading per station-hour (re-delivered hours are averaged, never double-counted)
    SELECT
        weather_station_id,
        ts_instant,
        AVG(temperature_c) AS temperature_c
    FROM staged
    GROUP BY weather_station_id, ts_instant
),
local_day AS (
    -- rule: Open-Meteo daily values are local calendar days starting 00:00 local time;
    -- the German archive point (Berlin) is in Europe/Berlin, so each UTC instant is
    -- assigned to its Europe/Berlin calendar date (not its UTC date)
    SELECT
        CAST(ts_instant AT TIME ZONE 'Europe/Berlin' AS DATE) AS local_date,
        temperature_c
    FROM hourly
),
daily AS (
    SELECT
        local_date,
        AVG(temperature_c) AS mean_temperature_c
    FROM local_day
    GROUP BY local_date
)
SELECT
    strftime(local_date, '%Y-%m-%d') AS local_date,
    mean_temperature_c AS value
FROM daily
ORDER BY local_date
