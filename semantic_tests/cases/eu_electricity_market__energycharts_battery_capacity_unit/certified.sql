-- Certified metric: currently installed generating power (GW) per country and year, Energy-Charts basis.
-- Unit rule (Energy-Charts API spec): installed-power series are in GW EXCEPT 'Battery storage (capacity)',
-- which is storage energy in GWh and must never be added to a GW power total.
-- Scope: only currently installed nameplate power counts; planned/target series are not installed
-- capacity, and 'Solar DC' is a second (DC-side) rating of the same PV fleet already counted as 'Solar AC'.
WITH staged AS (
    SELECT
        TRIM(country_iso2)                          AS country_iso2,
        TRIM("year")                                AS year,
        TRIM(production_type_code)                  AS production_type_code,
        TRY_CAST(installed_capacity_gw AS DOUBLE)   AS installed_value
    FROM generation_installed_power
),
classified AS (
    SELECT
        *,
        CASE WHEN production_type_code = 'Battery storage (capacity)' THEN 'GWh' ELSE 'GW' END AS source_unit,
        CASE
            WHEN production_type_code LIKE '%planned%'  THEN 'target'
            WHEN production_type_code = 'Solar DC'      THEN 'alt_rating'
            ELSE 'installed'
        END AS series_role
    FROM staged
),
power_rows AS (
    -- battery energy capacity (GWh) is excluded from the GW total; so are targets and the duplicate DC rating
    SELECT country_iso2, year, production_type_code, installed_value
    FROM classified
    WHERE source_unit = 'GW'
      AND series_role = 'installed'
      AND installed_value IS NOT NULL
)
SELECT
    country_iso2,
    year,
    SUM(installed_value) AS value
FROM power_rows
GROUP BY country_iso2, year
