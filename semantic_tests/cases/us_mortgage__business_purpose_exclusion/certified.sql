-- Certified metric: consumer-purpose mortgage dollar volume (HMDA LAR)
-- Rule: consumer aggregates include only loans NOT primarily for a business or
-- commercial purpose, i.e. dim_loan_features.business_or_commercial_purpose = '2'.
WITH stg_applications AS (
    SELECT application_id,
           activity_year,
           action_taken,
           loan_feature_id,
           CAST(loan_amount AS DOUBLE) AS loan_amount
    FROM fact_hmda_applications
    WHERE loan_amount IS NOT NULL
),
stg_loan_features AS (
    SELECT loan_feature_id,
           TRIM(business_or_commercial_purpose) AS business_or_commercial_purpose
    FROM dim_loan_features
),
consumer_loans AS (
    -- business-purpose exclusion: code 1 = primarily business/commercial,
    -- code 2 = not primarily business; NULL/other codes are not consumer-qualified
    SELECT a.*
    FROM stg_applications a
    JOIN stg_loan_features lf ON lf.loan_feature_id = a.loan_feature_id
    WHERE lf.business_or_commercial_purpose = '2'
)
SELECT activity_year,
       action_taken,
       SUM(loan_amount) AS value
FROM consumer_loans
GROUP BY activity_year, action_taken
