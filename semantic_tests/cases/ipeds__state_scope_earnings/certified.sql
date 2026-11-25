-- Certified metric: mean 10-year median earnings (College Scorecard) by control,
-- plus a national 'ALL' row. IPEDS jurisdiction scope: the national universe is
-- institutions located in the 50 states, DC AND other jurisdictions (territories,
-- freely associated states). No state-code filter is applied.
WITH staged AS (
    SELECT
        unitid,
        upper(trim(state))                         AS state,
        trim(control)                              AS control,
        try_cast(earnings_md_10yr AS DOUBLE)       AS earnings_md_10yr  -- 'NA' -> NULL
    FROM fact_scorecard_institution
),
jurisdiction_scope AS (
    -- Rule: keep every jurisdiction; tag group for transparency only.
    SELECT
        s.*,
        CASE WHEN s.state IN ('AS','FM','GU','MH','MP','PW','PR','VI')
             THEN 'other_jurisdictions' ELSE 'states_plus_dc' END AS jurisdiction_group
    FROM staged s
),
in_scope AS (
    SELECT * FROM jurisdiction_scope
    WHERE jurisdiction_group IN ('states_plus_dc', 'other_jurisdictions')
      AND earnings_md_10yr IS NOT NULL
)
SELECT control, avg(earnings_md_10yr) AS value
FROM in_scope
GROUP BY control
UNION ALL
SELECT 'ALL' AS control, avg(earnings_md_10yr) AS value
FROM in_scope
