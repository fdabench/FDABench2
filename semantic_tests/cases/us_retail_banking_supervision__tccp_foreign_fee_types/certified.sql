-- Certified metric: card products disclosing a percentage-based foreign transaction fee
-- Rule (TCCP data dictionary): "Foreign Transaction Fees Types" is a multiple-selection field;
-- a product has a percentage fee type if ANY of its semicolon-separated options mentions percentage
-- (option 2 "percentage of transaction amount" or option 4 "not a percentage, or a percentage subject to a minimum").
WITH staged AS (
    SELECT
        row_number() OVER ()                                   AS product_row,
        CAST("Issued by Top 25 Institution" AS VARCHAR)        AS issued_by_top25,
        CAST("Secured Card" AS VARCHAR)                        AS secured_card,
        NULLIF(TRIM("Foreign Transaction Fees Types"), '')     AS fx_fee_types
    FROM fact_cc_terms_survey
),
fee_options AS (
    -- explode the multi-select into one row per selected option
    SELECT s.product_row, TRIM(opt.unnest) AS fee_option
    FROM staged s, unnest(string_split(s.fx_fee_types, ';')) opt
    WHERE s.fx_fee_types IS NOT NULL
),
percentage_products AS (
    SELECT DISTINCT product_row
    FROM fee_options
    WHERE lower(fee_option) LIKE '%percentage%'
)
SELECT
    s.issued_by_top25,
    s.secured_card,
    CAST(COUNT(p.product_row) AS DOUBLE) AS value
FROM staged s
LEFT JOIN percentage_products p ON p.product_row = s.product_row
GROUP BY s.issued_by_top25, s.secured_card
ORDER BY s.issued_by_top25, s.secured_card
