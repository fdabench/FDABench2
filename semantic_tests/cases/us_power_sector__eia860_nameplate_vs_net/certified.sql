-- Certified metric: EIA-860 AC nameplate capacity (MW) of the operable generator inventory,
-- by report year and state. Rule: capacity basis is the generator NAMEPLATE rating in AC MW
-- ("Nameplate Capacity (MW)"), NOT net summer or net winter capacity.
WITH staged AS (
    SELECT
        report_year,
        COALESCE(NULLIF(TRIM("State"), ''), 'UNKNOWN')                 AS state,
        "Plant Code"                                                    AS plant_code,
        "Generator ID"                                                  AS generator_id,
        TRY_CAST(NULLIF(TRIM("Nameplate Capacity (MW)"), '') AS DOUBLE) AS nameplate_ac_mw,
        TRY_CAST(NULLIF(TRIM("Summer Capacity (MW)"), '') AS DOUBLE)    AS net_summer_mw  -- staged for reference; not the capacity basis
    FROM dim_generator_yearly_operable
),
capacity_basis AS (
    -- documented rule: capacity = generator nameplate in AC MW
    SELECT report_year, state, plant_code, generator_id, nameplate_ac_mw AS capacity_mw
    FROM staged
)
SELECT report_year, state, SUM(capacity_mw) AS value
FROM capacity_basis
GROUP BY report_year, state
