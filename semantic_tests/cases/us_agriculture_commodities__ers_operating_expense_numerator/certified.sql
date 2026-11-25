-- ERS operating-expense ratio:
-- (Total production expenses - interest expenses - capital consumption) / (value of production + Government payments)
-- NOTE: the published "Operating expenses" line (…PEOEEXP) is NOT the numerator.
WITH staged AS (
    SELECT CAST(Year AS INTEGER) AS yr,
           TRIM(State)            AS state,
           artificialKey          AS akey,
           CAST(Amount AS DOUBLE) AS amount
    FROM fact_farm_income_annual
    WHERE Amount IS NOT NULL
),
components AS (
    SELECT state, yr,
           MAX(CASE WHEN akey = 'EXA' || state || 'PE--EXP' THEN amount END) AS total_prod_exp,
           MAX(CASE WHEN akey = 'EXA' || state || 'IN--EXP' THEN amount END) AS interest_exp,
           MAX(CASE WHEN akey = 'EXA' || state || 'CC--EXP' THEN amount END) AS capital_consumption,
           MAX(CASE WHEN akey = 'FIA' || state || 'VPAS--P' THEN amount END) AS value_of_production,
           MAX(CASE WHEN akey = 'GPA' || state || 'GPTLVAP' THEN amount END) AS govt_payments
    FROM staged
    GROUP BY state, yr
),
complete AS (
    SELECT * FROM components
    WHERE total_prod_exp IS NOT NULL AND interest_exp IS NOT NULL AND capital_consumption IS NOT NULL
      AND value_of_production IS NOT NULL AND govt_payments IS NOT NULL
),
ratio_inputs AS (
    SELECT state, CAST(yr AS VARCHAR) AS year,
           total_prod_exp - interest_exp - capital_consumption AS numerator,
           value_of_production + govt_payments                 AS denominator
    FROM complete
    UNION ALL
    SELECT state, 'ALL' AS year,
           SUM(total_prod_exp - interest_exp - capital_consumption),
           SUM(value_of_production + govt_payments)
    FROM complete
    GROUP BY state
)
SELECT state, year, numerator / NULLIF(denominator, 0) AS value
FROM ratio_inputs
