-- Certified metric: closed-end mortgage loan dollars by activity year and action taken.
-- Rule (HMDA LAR data fields): open_end_line_of_credit '1' = open-end line of credit,
-- '2' = not an open-end line of credit. Closed-end aggregates keep only code '2'
-- (open-end HELOC-type lines and records with no open-end flag are excluded).
WITH stg_applications AS (
    SELECT
        application_id,
        TRIM(activity_year)               AS activity_year,
        TRIM(action_taken)                AS action_taken,
        loan_feature_id,
        CAST(loan_amount AS DOUBLE)       AS loan_amount
    FROM fact_hmda_applications
    WHERE loan_amount IS NOT NULL
),
stg_loan_features AS (
    SELECT loan_feature_id, TRIM(open_end_line_of_credit) AS open_end_line_of_credit
    FROM dim_loan_features
),
closed_end_applications AS (
    SELECT a.*
    FROM stg_applications a
    JOIN stg_loan_features lf ON lf.loan_feature_id = a.loan_feature_id
    WHERE lf.open_end_line_of_credit = '2'      -- exclude open-end lines of credit (code 1)
)
SELECT activity_year, action_taken, SUM(loan_amount) AS value
FROM closed_end_applications
GROUP BY activity_year, action_taken
