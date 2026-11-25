WITH staged AS (
    -- staging: ERS farm income annual series, nominal amounts in $1,000
    SELECT CAST(Year AS INTEGER) AS yr,
           TRIM(State)           AS state,
           TRIM(artificialKey)   AS series_key,
           CAST(Amount AS DOUBLE) AS amount_k
    FROM fact_farm_income_annual
    WHERE Amount IS NOT NULL
),
components AS (
    -- the three EBITC components; capital consumption (EXA..CC--EXP) is the ERS
    -- economic depreciation measure used instead of tax-code depreciation
    SELECT yr, state,
           MAX(CASE WHEN series_key = 'FIA' || state || 'NTFI--P' THEN amount_k END) AS net_farm_income,
           MAX(CASE WHEN series_key = 'EXA' || state || 'IN--EXP' THEN amount_k END) AS interest_expense,
           MAX(CASE WHEN series_key = 'EXA' || state || 'CC--EXP' THEN amount_k END) AS capital_consumption
    FROM staged
    GROUP BY yr, state
),
ebitc_year AS (
    -- rule: EBITC = net farm income + interest expense + capital consumption,
    -- only for state-years where all three components are reported
    SELECT state, yr,
           net_farm_income + interest_expense + capital_consumption AS ebitc
    FROM components
    WHERE net_farm_income IS NOT NULL
      AND interest_expense IS NOT NULL
      AND capital_consumption IS NOT NULL
)
SELECT state AS "State", CAST(yr AS VARCHAR) AS "Year", ebitc AS value
FROM ebitc_year
UNION ALL
SELECT state AS "State", 'ALL' AS "Year", SUM(ebitc) AS value
FROM ebitc_year
GROUP BY state
