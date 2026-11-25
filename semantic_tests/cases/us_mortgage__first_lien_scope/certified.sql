WITH stg_applications AS (
    SELECT application_id,
           activity_year,
           geography_id,
           loan_feature_id,
           TRY_CAST(loan_amount AS DOUBLE) AS loan_amount
    FROM fact_hmda_applications
    WHERE loan_amount IS NOT NULL
),
stg_loan_features AS (
    SELECT loan_feature_id, TRIM(lien_status) AS lien_status
    FROM dim_loan_features
),
stg_geography AS (
    SELECT geography_id, COALESCE(county_code, 'UNKNOWN') AS county_code
    FROM dim_geography
),
-- Business rule: first-lien aggregates use lien_status = '1' (secured by a first lien);
-- subordinate liens (lien_status = '2') are excluded.
first_lien_loans AS (
    SELECT a.activity_year, a.geography_id, a.loan_amount
    FROM stg_applications a
    JOIN stg_loan_features lf ON lf.loan_feature_id = a.loan_feature_id
    WHERE lf.lien_status = '1'
)
SELECT f.activity_year,
       g.county_code,
       SUM(f.loan_amount) AS value
FROM first_lien_loans f
JOIN stg_geography g ON g.geography_id = f.geography_id
GROUP BY f.activity_year, g.county_code
