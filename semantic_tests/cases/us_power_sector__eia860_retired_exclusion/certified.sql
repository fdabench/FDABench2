-- Certified metric: in-service AC nameplate capacity (MW) by EIA-860 report year and state.
-- Rule (EIA-860 instructions): generators with Status 'RE' (retired) are no longer in service
-- and are excluded from the in-service capacity total; the retired/canceled archive
-- (RE, CN = canceled, IP = indefinitely postponed) never contributes to in-service capacity.
WITH generator_history AS (
    SELECT report_year, "State" AS state, "Plant Code" AS plant_code, "Generator ID" AS generator_id,
           "Status" AS status, "Nameplate Capacity (MW)" AS nameplate_raw
    FROM dim_generator_yearly_operable
    UNION ALL
    SELECT report_year, "State", "Plant Code", "Generator ID",
           "Status", "Nameplate Capacity (MW)"
    FROM dim_generator_yearly_retired_and_canceled
),
staged AS (
    SELECT CAST(report_year AS INTEGER) AS report_year,
           TRIM(state) AS state,
           TRIM(status) AS status,
           TRY_CAST(nameplate_raw AS DOUBLE) AS nameplate_mw
    FROM generator_history
    WHERE COALESCE(TRIM(plant_code), '') <> ''          -- drop spreadsheet footnote rows
),
in_service AS (
    SELECT *
    FROM staged
    WHERE status NOT IN ('RE', 'CN', 'IP')              -- retired / canceled / postponed: not in service
)
SELECT report_year, state, SUM(nameplate_mw) AS value
FROM in_service
GROUP BY report_year, state
ORDER BY report_year, state
