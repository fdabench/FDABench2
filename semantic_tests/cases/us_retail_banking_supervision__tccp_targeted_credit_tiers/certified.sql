WITH staged AS (
    -- one row per surveyed card product (survey row), with cleaned attributes
    SELECT
        row_number() OVER ()                    AS survey_row_id,
        trim("Institution Name")                AS institution_name,
        trim("Product Name")                    AS product_name,
        trim("Issued by Top 25 Institution")    AS issued_by_top25,
        coalesce("Targeted Credit Tiers", '')   AS targeted_tiers_raw
    FROM fact_cc_terms_survey
),
-- Rule: Targeted Credit Tiers is a multiple-selection field. A product belongs to
-- EVERY tier listed in the cell, so the cell is split on ';' into one row per tier
-- (it is never compared as one whole string).
product_tier AS (
    SELECT DISTINCT
        s.survey_row_id,
        s.issued_by_top25,
        trim(t.tier) AS credit_tier
    FROM staged s,
         unnest(string_split(s.targeted_tiers_raw, ';')) AS t(tier)
    WHERE trim(t.tier) <> ''
)
SELECT
    credit_tier,
    issued_by_top25,
    count(DISTINCT survey_row_id)::DOUBLE AS value   -- surveyed products targeting the tier
FROM product_tier
GROUP BY credit_tier, issued_by_top25
ORDER BY credit_tier, issued_by_top25
