WITH staged AS (
    SELECT
        CAST(year(return_month_start) AS VARCHAR) AS return_year,
        CAST(evidenced_spend AS DOUBLE)           AS evidenced_spend,
        trim(coalesce(sme_status_at_time, ''))    AS sme_status_at_award
    FROM fact_gcloud_sales_pre2019
    WHERE evidenced_spend IS NOT NULL
),
attributed AS (
    -- Rule: SME attribution uses the supplier's SME status at the time of the award
    -- (sme_status_at_time), never the supplier's current register status (current_sme_status).
    SELECT
        return_year,
        evidenced_spend,
        CASE WHEN sme_status_at_award IN ('Micro', 'Small', 'Medium', 'SME (Unclassified)')
             THEN evidenced_spend ELSE 0 END AS sme_spend
    FROM staged
),
by_year AS (
    SELECT return_year, sum(sme_spend) AS sme_spend, sum(evidenced_spend) AS total_spend
    FROM attributed GROUP BY return_year
),
all_years AS (
    SELECT 'ALL' AS return_year, sum(sme_spend) AS sme_spend, sum(evidenced_spend) AS total_spend
    FROM attributed
)
SELECT return_year, sme_spend / total_spend AS value
FROM (SELECT * FROM by_year UNION ALL SELECT * FROM all_years)
