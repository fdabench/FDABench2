WITH staged AS (
    SELECT
        report_year,
        TRIM(State)                                                      AS state,
        TRIM("Plant Code")                                               AS plant_code,
        TRIM("Generator ID")                                             AS generator_id,
        TRIM(Status)                                                     AS status,
        TRY_CAST(NULLIF(TRIM("Nameplate Capacity (MW)"), '') AS DOUBLE) AS nameplate_mw
    FROM dim_generator_yearly_operable
),
operating AS (
    -- EIA-860 rule: only status OP ("Operating - in service (commercial operation)")
    -- counts toward the operating fleet; SB (standby), OS (out of service) and
    -- OA (out of service, expected to return) are operable but NOT operating.
    SELECT * FROM staged
    WHERE status = 'OP'
      AND plant_code <> '' AND generator_id <> ''
)
SELECT report_year, state, SUM(nameplate_mw) AS value
FROM operating
GROUP BY report_year, state
