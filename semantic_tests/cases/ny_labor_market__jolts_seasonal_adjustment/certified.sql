WITH series AS (                      -- staging: JOLTS series catalog, trimmed codes
  SELECT rtrim(series_id) AS series_id,
         trim(seasonal) AS seasonal,
         trim(industry_code) AS industry_code, trim(state_code) AS state_code,
         trim(area_code) AS area_code, trim(sizeclass_code) AS sizeclass_code,
         trim(dataelement_code) AS dataelement_code, trim(ratelevel_code) AS ratelevel_code
  FROM dim_jolts_series_ny
), obs AS (                           -- staging: monthly observations
  SELECT rtrim(series_id) AS series_id, CAST(year AS INTEGER) AS year, period,
         report_month, CAST(value AS DOUBLE) AS value
  FROM fact_jolts_state_monthly_ny
  WHERE period LIKE 'M%' AND period <> 'M13' AND value IS NOT NULL
), sa_series AS (                     -- RULE: seasonally adjusted (S) series only, never U
  SELECT * FROM series
  WHERE seasonal = 'S'
    AND state_code = '36' AND area_code = '00000'
    AND industry_code = '000000' AND sizeclass_code = '00'
), dedup AS (                         -- same observation loaded from several source files
  SELECT DISTINCT o.series_id, o.report_month, o.value
  FROM obs o JOIN sa_series s USING (series_id)
)
SELECT o.report_month, s.dataelement_code, s.ratelevel_code, max(o.value) AS value
FROM dedup o JOIN sa_series s USING (series_id)
GROUP BY o.report_month, s.dataelement_code, s.ratelevel_code
ORDER BY 1, 2, 3
