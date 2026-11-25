-- Certified metric: ENTSO-E actual generation (MW) per year and production type, Germany.
-- Rule: actual generation for a period = arithmetic AVERAGE of the available instantaneous
-- net-output values (MW). It stays a power value in MW; hourly MW values are NOT summed.
WITH staged AS (
    SELECT
        country_iso2,
        TRIM(production_type_code)          AS production_type_code,
        CAST(ts_utc AS TIMESTAMPTZ)         AS ts,
        CAST(year AS INTEGER)               AS year,
        CAST(generation_mw AS DOUBLE)       AS generation_mw
    FROM energycharts_de
    WHERE country_iso2 = 'DE'
),
logical_mtu AS (
    -- collapse the physical copies of each market time unit to one logical value
    SELECT year, production_type_code, ts, AVG(generation_mw) AS mtu_mw
    FROM staged
    GROUP BY year, production_type_code, ts
),
available AS (
    -- only available (non-NULL) instantaneous values enter the average
    SELECT * FROM logical_mtu WHERE mtu_mw IS NOT NULL
)
SELECT
    year,
    production_type_code,
    AVG(mtu_mw) AS value          -- average power, MW (not a sum, not MWh)
FROM available
GROUP BY year, production_type_code
