WITH stg_applications AS (
    SELECT application_id,
           loan_feature_id,
           activity_year,
           TRIM(action_taken)                 AS action_taken,
           TRY_CAST(loan_amount AS DOUBLE)    AS loan_amount_usd
    FROM fact_hmda_applications
),
stg_loan_features AS (
    SELECT loan_feature_id, TRIM(loan_purpose) AS loan_purpose
    FROM dim_loan_features
),
refinance_applications AS (
    -- HMDA refinancing purposes: 31 = refinancing, 32 = cash-out refinancing
    SELECT a.*, lf.loan_purpose
    FROM stg_applications a
    JOIN stg_loan_features lf ON a.loan_feature_id = lf.loan_feature_id
    WHERE lf.loan_purpose IN ('31', '32')
),
refinance_originations AS (
    -- Rule (memo K-2023-REFI-SCOPE): refinance volume = originated loans only (action_taken = 1);
    -- approved-but-not-accepted (action_taken = 2) is excluded from reported volume.
    SELECT * FROM refinance_applications
    WHERE action_taken = '1'
)
SELECT activity_year,
       COALESCE(loan_purpose, 'ALL') AS loan_purpose,
       SUM(loan_amount_usd)          AS value
FROM refinance_originations
GROUP BY GROUPING SETS ((activity_year, loan_purpose), (activity_year))
ORDER BY activity_year, loan_purpose
