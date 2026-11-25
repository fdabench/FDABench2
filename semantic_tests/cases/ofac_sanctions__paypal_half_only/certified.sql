-- Certified metric: OFAC base penalty for PayPal, Inc.'s Cuba (CACR, 31 CFR part 515) transaction set.
-- Documented rule (case release): the CACR set was voluntarily self-disclosed and non-egregious,
-- so its base penalty is one-half of the transaction value ($19,344.89 -> $9,672.45).
WITH settlement AS (
    SELECT case_id, respondent_name, year
    FROM fact_enforcement_settlement
    WHERE respondent_name = 'PayPal, Inc.'                    -- the case whose release documents the half rate
),
violation_stg AS (
    SELECT case_id, program_code, violation_seq,
           TRY_CAST(REPLACE(REPLACE(violation_value_usd, '$', ''), ',', '') AS DOUBLE) AS value_usd
    FROM fact_enforcement_violation
),
cacr_rows AS (
    -- the CACR set is the CUBA program; other programs (WMDPSR egregious, ITSR, GTSR) are separate sets
    SELECT s.respondent_name, s.year, v.case_id, v.value_usd
    FROM settlement s JOIN violation_stg v ON v.case_id = s.case_id
    WHERE v.program_code = 'CUBA' AND v.value_usd IS NOT NULL
),
transaction_value AS (
    -- one transaction set per case: repeated rows carry the same value, count it once (never SUM)
    SELECT respondent_name, year, MAX(value_usd) AS transaction_value_usd
    FROM cacr_rows
    GROUP BY respondent_name, year
),
base_penalty AS (
    SELECT respondent_name, year, 0.5 * transaction_value_usd AS value   -- non-egregious VSD rate: one-half
    FROM transaction_value
)
SELECT respondent_name, CAST(year AS VARCHAR) AS year, value FROM base_penalty
