WITH stg_applications AS (
    SELECT TRIM(application_id) AS application_id,
           TRIM(activity_year)  AS activity_year,
           TRIM(action_taken)   AS action_taken,
           TRIM(property_id)    AS property_id
    FROM fact_hmda_applications
),
stg_property AS (
    SELECT TRIM(property_id)    AS property_id,
           TRIM(occupancy_type) AS occupancy_type
    FROM dim_property
),
-- Rule: principal-residence lending is occupancy_type = '1' only
-- (HMDA code 1 - Principal residence). Second residences (2) and
-- investment properties (3) are separate categories and are excluded.
principal_residence_apps AS (
    SELECT a.application_id, a.activity_year, a.action_taken
    FROM stg_applications a
    JOIN stg_property p ON p.property_id = a.property_id
    WHERE p.occupancy_type = '1'
)
SELECT activity_year,
       action_taken,
       CAST(COUNT(application_id) AS DOUBLE) AS value
FROM principal_residence_apps
GROUP BY activity_year, action_taken
