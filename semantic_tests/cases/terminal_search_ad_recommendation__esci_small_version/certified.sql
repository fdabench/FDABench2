-- Certified metric: ESCI Task 1 (query-product ranking) judgement count by locale and split.
-- Rule: Task 1 uses the reduced dataset only, i.e. examples with small_version = 1
-- (README: df_task_1 = df_examples_products[df_examples_products["small_version"] == 1]).
WITH staged AS (
    SELECT
        example_id,
        query_id,
        product_id,
        lower(trim(product_locale))                 AS product_locale,
        lower(trim(split))                          AS split,
        TRY_CAST(trim(small_version) AS INTEGER)    AS small_version
    FROM search_query_amazon_query_product
),
task1_examples AS (
    -- business rule: reduced (small_version = 1) subset only, not the full examples table
    SELECT *
    FROM staged
    WHERE small_version = 1
)
SELECT
    product_locale,
    split,
    COUNT(*)::DOUBLE AS value
FROM task1_examples
GROUP BY product_locale, split
