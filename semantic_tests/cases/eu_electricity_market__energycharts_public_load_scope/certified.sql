WITH load_staged AS (
  -- staging: Energy-Charts DE public-grid load feed (MW average per UTC hour = MWh);
  -- the raw feed stores every hour as several identical physical copies
  SELECT UPPER(TRIM(country_iso2)) AS country_iso2,
         ts_utc,
         CAST(year AS INTEGER) AS year,
         CAST(load_mw AS DOUBLE) AS load_mw
  FROM energycharts_de_2
  WHERE load_mw IS NOT NULL
),
public_grid_load_de AS (
  -- rule: Energy-Charts public-grid load = grid consumption + grid losses,
  -- WITHOUT pumped-storage consumption and plant / solar self-consumption.
  -- It is taken from the published load series, NOT rebuilt from the generation
  -- mix (energycharts_de), which carries pumped-storage consumption, cross-border
  -- trading and other categories outside the load scope.
  -- dedup: one logical observation per UTC hour
  SELECT year, ts_utc, AVG(load_mw) AS load_mwh
  FROM load_staged
  WHERE country_iso2 = 'DE'
  GROUP BY year, ts_utc
)
SELECT year, SUM(load_mwh) AS value
FROM public_grid_load_de
GROUP BY year
ORDER BY year
