WITH staged_awards AS (
    SELECT
        notice_id,
        CAST(award_value_gbp AS DOUBLE)                         AS award_value_gbp,
        COALESCE(CAST(year(awarded_date) AS VARCHAR), 'UNKNOWN') AS award_year,
        lower(COALESCE(matched_terms, ''))                      AS matched_terms_lc
    FROM fact_procurement_award
),
gcloud_charges AS (
    -- Rule scope: invoiced charges on G-Cloud-tagged awards with a known value
    SELECT award_year, award_value_gbp
    FROM staged_awards
    WHERE award_value_gbp IS NOT NULL
      AND matched_terms_lc LIKE '%g_cloud%'
),
rate AS (
    -- Documented CURRENT management charge rate (0.75%), not the 1% contractual ceiling
    SELECT 0.0075 AS management_charge_rate
),
by_year AS (
    SELECT award_year, SUM(award_value_gbp) AS charges_gbp
    FROM gcloud_charges GROUP BY award_year
    UNION ALL
    SELECT 'ALL' AS award_year, SUM(award_value_gbp) FROM gcloud_charges
)
SELECT b.award_year, b.charges_gbp * r.management_charge_rate AS value
FROM by_year b CROSS JOIN rate r
