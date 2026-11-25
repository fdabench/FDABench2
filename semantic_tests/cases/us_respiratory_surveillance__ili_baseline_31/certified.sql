-- Certified metric: weeks of national outpatient ILI above the CDC national ILI baseline
-- Rule (ILINet overview): "During the 2025-2026 influenza season, the national baseline is 3.1%."
-- The 2.0% "low activity" level is NOT the alert baseline.
WITH params AS (
    SELECT 3.1::DOUBLE AS national_ili_baseline_pct
),
staged AS (
    SELECT
        mmwr_year,
        TRY_CAST(mmwr_week AS INTEGER) AS mmwr_week,
        TRY_CAST(issue AS INTEGER)     AS issue,
        TRY_CAST(ili AS DOUBLE)        AS ili_pct
    FROM fact_ili_weekly
    WHERE state_code = 'US'            -- national aggregate (already population-weighted by CDC)
      AND age_group_code = 'total'     -- all ages
),
latest_issue AS (
    -- each MMWR week appears in many publication issues (revisions): keep the latest one
    SELECT *
    FROM staged
    QUALIFY ROW_NUMBER() OVER (PARTITION BY mmwr_year, mmwr_week ORDER BY issue DESC) = 1
),
flagged AS (
    SELECT l.mmwr_year, l.mmwr_week,
           CASE WHEN l.ili_pct > p.national_ili_baseline_pct THEN 1 ELSE 0 END AS above_baseline
    FROM latest_issue l CROSS JOIN params p
)
SELECT mmwr_year, SUM(above_baseline)::DOUBLE AS value
FROM flagged
GROUP BY mmwr_year
ORDER BY mmwr_year
