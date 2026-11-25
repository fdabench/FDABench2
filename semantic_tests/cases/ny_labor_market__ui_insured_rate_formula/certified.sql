-- Certified metric: NY weekly insured unemployment rate (ETA 539: c19 = c17 * 100 / c18)
-- numerator = continued claims (insured unemployment), denominator = covered employment; never initial claims
WITH staged AS (
    SELECT
        TRIM(state)                                   AS state,
        TRIM(program_code)                            AS program_code,
        CAST(TRY_CAST(report_week_ending AS DATE) AS VARCHAR) AS report_week_ending,
        CAST(initial_claims     AS BIGINT)            AS initial_claims,      -- c3: not part of the rate
        CAST(continued_claims   AS BIGINT)            AS continued_claims,    -- c17: insured unemployment
        CAST(covered_employment AS BIGINT)            AS covered_employment   -- c18: covered employment
    FROM fact_ui_weekly_claims
),
headline AS (
    -- New York all-programs headline record, one row per report week
    SELECT * FROM staged
    WHERE state = 'New York' AND program_code = 'ALL'
      AND report_week_ending IS NOT NULL
),
rule_applied AS (
    -- rule: rate = continued claims * 100 / covered employment; undefined when covered employment is missing or zero
    SELECT report_week_ending,
           continued_claims * 100.0 / covered_employment AS insured_unemployment_rate
    FROM headline
    WHERE continued_claims IS NOT NULL
      AND covered_employment IS NOT NULL AND covered_employment > 0
)
SELECT report_week_ending,
       insured_unemployment_rate AS value
FROM rule_applied
