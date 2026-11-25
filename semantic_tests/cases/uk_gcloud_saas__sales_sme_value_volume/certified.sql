-- Certified metric: SME share of G-Cloud sales (pre-2019 panel), by VALUE.
-- Rule: SME share = SME evidenced spend / total evidenced spend. Volume (row count) is NOT the share.
WITH staged AS (
    SELECT
        CAST(year(return_month_start) AS VARCHAR)          AS sales_year,
        CAST(evidenced_spend AS DOUBLE)                    AS spend,
        TRIM(COALESCE(sme_status_at_time, ''))             AS sme_status_at_time
    FROM fact_gcloud_sales_pre2019
),
classified AS (
    -- SME classification uses the supplier's status at the time of the award
    SELECT sales_year, spend,
           sme_status_at_time IN ('Micro', 'Small', 'Medium', 'SME (Unclassified)') AS is_sme
    FROM staged
),
by_year AS (
    SELECT sales_year,
           SUM(CASE WHEN is_sme THEN spend ELSE 0 END) AS sme_value,
           SUM(spend)                                   AS total_value
    FROM classified
    GROUP BY sales_year
),
with_all AS (
    SELECT sales_year, sme_value, total_value FROM by_year
    UNION ALL
    SELECT 'ALL', SUM(sme_value), SUM(total_value) FROM by_year
)
-- value share: spend-weighted, not a count of SME spend lines
SELECT sales_year, sme_value / total_value AS value
FROM with_all
ORDER BY sales_year
