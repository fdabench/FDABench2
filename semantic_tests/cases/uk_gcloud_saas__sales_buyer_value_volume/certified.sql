-- Certified metric: Central Government buyer share of G-Cloud sales (pre-2019 returns),
-- measured BY SALES VALUE (evidenced spend, ex VAT), not by number of spend lines.
WITH staged AS (
    SELECT
        CAST(substr(return_month_iso, 1, 4) AS VARCHAR) AS sales_year,
        CAST(framework AS VARCHAR)                      AS framework,
        trim(sector)                                    AS sector,
        CAST(evidenced_spend AS DOUBLE)                 AS evidenced_spend
    FROM fact_gcloud_sales_pre2019
    WHERE return_month_iso IS NOT NULL
      AND evidenced_spend IS NOT NULL
),
valued AS (
    -- Rule: buyer share numerator/denominator are sums of sales value (credits included),
    -- the denominator is ALL sectors, not just the two highlighted buyer groups.
    SELECT
        sales_year,
        framework,
        CASE WHEN sector = 'Central Government' THEN evidenced_spend ELSE 0 END AS central_value,
        evidenced_spend                                                          AS total_value
    FROM staged
),
rolled AS (
    SELECT
        COALESCE(sales_year, 'ALL') AS sales_year,
        COALESCE(framework, 'ALL')  AS framework,
        SUM(central_value)          AS central_value,
        SUM(total_value)            AS total_value
    FROM valued
    GROUP BY GROUPING SETS ((sales_year, framework), (sales_year), (framework), ())
)
SELECT sales_year, framework, central_value / NULLIF(total_value, 0) AS value
FROM rolled
WHERE total_value <> 0
ORDER BY sales_year, framework
