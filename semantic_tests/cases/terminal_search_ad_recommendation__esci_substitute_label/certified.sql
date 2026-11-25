-- Certified metric: ESCI Task 3 substitute judgments by marketplace locale and split.
-- Rule: a judgment is a substitute only when esci_label = 'S' (E and C are relevant but NOT substitutes).
WITH staged AS (
    SELECT
        example_id,
        TRIM(product_locale)      AS product_locale,
        TRIM(split)               AS split,
        UPPER(TRIM(esci_label))   AS esci_label,
        TRIM(large_version)       AS large_version
    FROM search_query_amazon_query_product
),
task3_population AS (
    -- Task 3 uses the large version of the data set
    SELECT * FROM staged WHERE large_version = '1'
),
labeled AS (
    SELECT
        product_locale,
        split,
        CASE WHEN esci_label = 'S' THEN 1 ELSE 0 END AS substitute_label
    FROM task3_population
)
SELECT
    product_locale,
    split,
    CAST(SUM(substitute_label) AS DOUBLE) AS value
FROM labeled
GROUP BY product_locale, split
