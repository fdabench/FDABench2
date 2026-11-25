-- Certified metric: number of surveyed credit card products (TCCP) that offer Access to Free Credit Scores.
-- Rule: TCCP "Services" is a multiple-selection field (options separated by ';'), so a product counts
-- when the free-credit-score option appears anywhere in its selection list, not only when it is the sole service.
WITH staged AS (
    SELECT
        row_number() OVER ()                      AS survey_row_id,
        trim("Availability of Credit Card Plan")  AS availability,
        trim("Issued by Top 25 Institution")      AS top25_issuer,
        "Services"                                AS services_raw
    FROM fact_cc_terms_survey
),
service_options AS (
    -- explode the multi-select field: one list of trimmed options per product row
    SELECT survey_row_id, availability, top25_issuer,
           list_transform(string_split(coalesce(services_raw, ''), ';'), x -> trim(x)) AS service_list
    FROM staged
),
free_score_flag AS (
    -- rule: product offers free credit scores if ANY selected option is that service
    SELECT survey_row_id, availability, top25_issuer,
           list_contains(service_list, 'Access to Free Credit Scores') AS offers_free_score
    FROM service_options
)
SELECT
    coalesce(availability, 'ALL') AS availability,
    coalesce(top25_issuer, 'ALL') AS top25_issuer,
    CAST(count(*) FILTER (WHERE offers_free_score) AS DOUBLE) AS value
FROM free_score_flag
GROUP BY GROUPING SETS ((availability, top25_issuer), (availability), (top25_issuer), ())
