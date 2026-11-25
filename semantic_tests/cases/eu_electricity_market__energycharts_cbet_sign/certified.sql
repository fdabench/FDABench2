-- Certified metric: German net cross-border electricity import (Energy-Charts CBET), by year and partner country.
-- Source convention (Energy-Charts API /cbet): "Positive values indicate an import of electricity,
-- whereas negative values show electricity exports." Values are reported from Germany's (DE) view,
-- so the stored sign is kept as-is: positive = net import into DE, negative = net export from DE.
WITH staging AS (
    SELECT
        CAST(year AS INTEGER)            AS year,
        TRIM(ts_utc)                     AS ts_utc,
        UPPER(TRIM(country_from_iso2))   AS reporting_country,
        UPPER(TRIM(country_to_iso2))     AS partner_iso2,
        CAST(net_flow_mw AS DOUBLE)      AS net_flow
    FROM energycharts_de_3
    WHERE net_flow_mw IS NOT NULL
),
dedup AS (
    -- The load stores each hourly reading several times as exact copies: keep one per hour and partner.
    SELECT DISTINCT year, ts_utc, reporting_country, partner_iso2, net_flow
    FROM staging
),
partners AS (
    -- Only real neighbouring countries. 'XX' (label 'sum') is the source's all-partner hourly total,
    -- adding it next to the countries would count each flow twice.
    SELECT * FROM dedup
    WHERE reporting_country = 'DE'
      AND partner_iso2 <> 'XX'
),
signed AS (
    -- Rule: documented sign kept; do NOT negate by reading country_from -> country_to as an export.
    SELECT year, partner_iso2, net_flow AS net_import
    FROM partners
)
SELECT year, partner_iso2, SUM(net_import) AS value
FROM signed
GROUP BY year, partner_iso2
ORDER BY year, partner_iso2
