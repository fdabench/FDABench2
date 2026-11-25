-- Certified metric: ERS farm-sector asset turnover, United States, by year.
-- Asset turnover = (value of production + government payments) / average(assets(t), assets(t-1))
WITH staged AS (
    SELECT CAST(Year AS INTEGER) AS Year,
           TRIM(State) AS State,
           TRIM(artificialKey) AS series_key,
           TRIM(VariableDescriptionPart1) AS part1,
           TRIM(VariableDescriptionPart2) AS part2,
           CAST(Amount AS DOUBLE) AS amount_k_usd          -- all three series are in $1,000
    FROM fact_farm_income_annual
    WHERE TRIM(State) = 'US'
),
series AS (
    -- one value per year and series (MAX collapses any repeated load of the same series/year)
    SELECT Year,
           MAX(CASE WHEN series_key = 'FIAUSVPAS--P' THEN amount_k_usd END) AS value_of_production,
           MAX(CASE WHEN part1 = 'Government payments' AND part2 = 'Total' THEN amount_k_usd END) AS government_payments,
           MAX(CASE WHEN series_key = 'FAAUSFA--EXP' THEN amount_k_usd END) AS farm_assets_end
    FROM staged
    GROUP BY Year
),
with_prior AS (
    SELECT s.*,
           p.farm_assets_end AS farm_assets_begin                 -- assets(t-1): previous calendar year
    FROM series s
    LEFT JOIN series p ON p.Year = s.Year - 1
),
rule AS (
    -- documented rule: denominator is the AVERAGE of beginning and ending assets, not ending assets alone
    SELECT Year,
           value_of_production + government_payments AS gross_revenue,
           (farm_assets_end + farm_assets_begin) / 2.0 AS average_assets
    FROM with_prior
    WHERE value_of_production IS NOT NULL
      AND government_payments IS NOT NULL
      AND farm_assets_end IS NOT NULL
      AND farm_assets_begin IS NOT NULL                          -- years without a prior balance sheet are not reported
)
SELECT Year, gross_revenue / average_assets AS value
FROM rule
ORDER BY Year
