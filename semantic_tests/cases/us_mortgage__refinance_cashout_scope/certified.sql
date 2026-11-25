WITH stg_applications AS (
    SELECT application_id,
           activity_year,
           action_taken,
           loan_feature_id,
           TRY_CAST(loan_amount AS DOUBLE) AS loan_amount_usd
    FROM fact_hmda_applications
),
stg_loan_features AS (
    SELECT loan_feature_id, TRIM(loan_purpose) AS loan_purpose
    FROM dim_loan_features
),
originated AS (
    -- only completed loans: HMDA action_taken 1 = Loan originated
    SELECT a.*, f.loan_purpose
    FROM stg_applications a
    JOIN stg_loan_features f ON a.loan_feature_id = f.loan_feature_id
    WHERE a.action_taken = '1'
),
refinance_scope AS (
    -- refinance activity = regular refinancing (31) PLUS cash-out refinancing (32)
    SELECT *
    FROM originated
    WHERE loan_purpose IN ('31', '32')
)
SELECT activity_year,
       SUM(loan_amount_usd) AS value
FROM refinance_scope
GROUP BY activity_year
ORDER BY activity_year
