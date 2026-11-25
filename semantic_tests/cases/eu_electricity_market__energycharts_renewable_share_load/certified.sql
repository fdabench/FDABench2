WITH gen_staged AS (
  -- staging: Energy-Charts DE public net generation, one row per physical copy
  SELECT CAST(year AS INTEGER) AS year, production_type_code, ts_utc,
         CAST(generation_mw AS DOUBLE) AS generation_mw
  FROM energycharts_de
  WHERE generation_mw IS NOT NULL
),
gen_logical AS (
  -- dedup: one logical observation per (production type, UTC hour)
  SELECT year, production_type_code, ts_utc, AVG(generation_mw) AS mwh
  FROM gen_staged
  GROUP BY year, production_type_code, ts_utc
),
renewable_by_year AS (
  -- numerator: renewable electricity (dim_production_type.renewable_flag = '1')
  SELECT g.year, SUM(g.mwh) AS renewable_mwh
  FROM gen_logical g
  JOIN dim_production_type d USING (production_type_code)
  WHERE d.renewable_flag = '1'
  GROUP BY g.year
),
load_logical AS (
  -- dedup: one load observation per UTC hour
  SELECT CAST(year AS INTEGER) AS year, ts_utc, AVG(CAST(load_mw AS DOUBLE)) AS load_mwh
  FROM energycharts_de_2
  WHERE load_mw IS NOT NULL
  GROUP BY 1, 2
),
load_by_year AS (
  -- denominator: LOAD (not total generation), per Energy-Charts renewable share definition
  SELECT year, SUM(load_mwh) AS load_mwh FROM load_logical GROUP BY year
)
SELECT r.year, 100.0 * r.renewable_mwh / l.load_mwh AS value
FROM renewable_by_year r
JOIN load_by_year l USING (year)
ORDER BY r.year
