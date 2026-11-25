-- Certified metric: ERS net-farm-income-to-gross-revenue ratio.
-- Rule (ERS farm sector financial ratios documentation): gross revenues =
--   value of agricultural sector production + total direct government payments.
WITH staged AS (
    SELECT CAST(Year AS INTEGER)        AS yr,
           TRIM(State)                  AS state,
           TRIM(VariableDescriptionPart1) AS part1,
           TRIM(VariableDescriptionPart2) AS part2,
           CAST(Amount AS DOUBLE)       AS amount_k_usd   -- native $1,000 units
    FROM fact_farm_income_annual
    WHERE Amount IS NOT NULL
),
components AS (
    -- one row per state-year with the three ERS components
    SELECT state, yr,
           MAX(CASE WHEN part1 = 'Net income' AND part2 = 'Farm income' THEN amount_k_usd END)                       AS net_farm_income,
           MAX(CASE WHEN part1 = 'Value of production' AND part2 = 'Total agricultural sector' THEN amount_k_usd END) AS value_of_production,
           MAX(CASE WHEN part1 = 'Government payments' AND part2 = 'Total' THEN amount_k_usd END)                     AS direct_govt_payments
    FROM staged
    GROUP BY state, yr
),
complete AS (
    -- only state-years where every component is published
    SELECT *,
           value_of_production + direct_govt_payments AS gross_revenue   -- ERS gross revenue definition
    FROM components
    WHERE net_farm_income IS NOT NULL
      AND value_of_production IS NOT NULL
      AND direct_govt_payments IS NOT NULL
),
by_year AS (
    SELECT state AS State, CAST(yr AS VARCHAR) AS Year,
           SUM(net_farm_income) AS ni, SUM(gross_revenue) AS gr
    FROM complete
    GROUP BY state, yr
),
all_years AS (
    -- pooled ratio over all available years: sum of numerators / sum of denominators
    SELECT state AS State, 'ALL' AS Year,
           SUM(net_farm_income) AS ni, SUM(gross_revenue) AS gr
    FROM complete
    GROUP BY state
)
SELECT State, Year, ni / gr AS value
FROM (SELECT * FROM by_year UNION ALL SELECT * FROM all_years)
ORDER BY State, Year
