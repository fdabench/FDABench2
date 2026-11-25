-- Certified metric: mean 10 m wind speed for the German (Berlin) Open-Meteo station, in m/s, by calendar year (UTC) plus archive-wide 'ALL'.
-- Rule: Open-Meteo returns wind_speed_10m in its default unit km/h; convert to m/s (divide by 3.6) before reporting.
WITH staged AS (
    SELECT
        weather_station_id,
        CAST(year AS INTEGER)            AS obs_year,
        CAST(wind_speed_10m AS DOUBLE)   AS wind_speed_10m_kmh   -- Open-Meteo default unit: km/h
    FROM openmeteo_de
    WHERE wind_speed_10m IS NOT NULL
),
converted AS (
    SELECT
        obs_year,
        wind_speed_10m_kmh / 3.6         AS wind_speed_10m_ms    -- km/h -> m/s
    FROM staged
),
by_year AS (
    SELECT
        CASE WHEN GROUPING(obs_year) = 1 THEN 'ALL' ELSE CAST(obs_year AS VARCHAR) END AS year,
        AVG(wind_speed_10m_ms)           AS value
    FROM converted
    GROUP BY GROUPING SETS ((obs_year), ())
)
SELECT year, value FROM by_year ORDER BY year
