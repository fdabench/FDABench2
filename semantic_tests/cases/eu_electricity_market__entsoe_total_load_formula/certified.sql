-- Certified metric: ENTSO-E actual total load (including losses, without stored energy), Germany, MWh per month.
-- Total load = net generation - exports + imports - energy absorbed by storage.
WITH staged AS (
    SELECT
        CAST(ts_utc AS TIMESTAMP)        AS ts,
        TRIM(production_type_code)       AS production_type_code,
        CAST(generation_mw AS DOUBLE)    AS mw
    FROM energycharts_de
    WHERE generation_mw IS NOT NULL
),
dedup AS (
    -- source table carries repeated physical copies of each (hour, type) observation
    SELECT ts, production_type_code, AVG(mw) AS mw
    FROM staged
    GROUP BY ts, production_type_code
),
hourly_balance AS (
    SELECT
        ts,
        SUM(mw) FILTER (WHERE production_type_code <> 'Cross border electricity trading'
                          AND production_type_code NOT ILIKE '%consumption%')            AS net_generation_mw,
        SUM(mw) FILTER (WHERE production_type_code = 'Cross border electricity trading') AS net_imports_mw,   -- imports - exports
        -SUM(mw) FILTER (WHERE production_type_code ILIKE '%consumption%')               AS absorbed_energy_mw -- storage charging, positive
    FROM dedup
    GROUP BY ts
),
hourly_load AS (
    SELECT ts,
           net_generation_mw + net_imports_mw - absorbed_energy_mw AS total_load_mw
    FROM hourly_balance
)
SELECT
    EXTRACT(year FROM ts)::INTEGER  AS year,
    EXTRACT(month FROM ts)::INTEGER AS month,
    SUM(total_load_mw)              AS value   -- hourly MW summed = MWh
FROM hourly_load
GROUP BY 1, 2
ORDER BY 1, 2
