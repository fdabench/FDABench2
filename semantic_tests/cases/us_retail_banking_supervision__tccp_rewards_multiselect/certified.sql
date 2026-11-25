-- Certified metric: number of TCCP card products that offer cashback rewards.
-- Rule: "Rewards" is a multiple-selection field (semicolon-delimited options); a product
-- offers cashback whenever 'Cashback rewards' is ONE OF its selected options, even when it
-- also offers travel-related or other rewards.
WITH staged AS (
    SELECT
        CAST("Report Date" AS VARCHAR)                         AS report_date,
        COALESCE(NULLIF(TRIM("Issued by Top 25 Institution"), ''), 'Unknown') AS top25_issuer,
        COALESCE(NULLIF(TRIM("Availability of Credit Card Plan"), ''), 'Unknown') AS plan_availability,
        "Institution Name"                                      AS institution_name,
        "Product Name"                                          AS product_name,
        -- split the multi-select field into its individual options
        list_transform(string_split(COALESCE("Rewards", ''), ';'), x -> TRIM(x)) AS reward_options
    FROM fact_cc_terms_survey
),
cashback_products AS (
    -- membership test on the option list, NOT equality on the whole field
    SELECT *
    FROM staged
    WHERE list_contains(reward_options, 'Cashback rewards')
)
SELECT
    report_date,
    top25_issuer,
    plan_availability,
    CAST(COUNT(*) AS DOUBLE) AS value
FROM cashback_products
GROUP BY report_date, top25_issuer, plan_availability
ORDER BY report_date, top25_issuer, plan_availability
