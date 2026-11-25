-- Certified metric: number of relevant ESCI judgements (query-product pairs)
-- Rule (ESCI README): Exact, Substitute and Complement are relevant; Irrelevant is not.
WITH staged AS (
    SELECT
        example_id,
        lower(trim(product_locale))           AS product_locale,
        lower(trim(split))                    AS split,
        CAST(try_cast(small_version AS INTEGER) AS VARCHAR) AS small_version,
        upper(trim(esci_label))               AS esci_label
    FROM search_query_amazon_query_product
),
relevance AS (
    SELECT *,
           CASE WHEN esci_label IN ('E', 'S', 'C') THEN 1   -- Exact, Substitute, Complement = relevant
                WHEN esci_label = 'I' THEN 0                 -- Irrelevant = not relevant
                ELSE 0 END AS is_relevant
    FROM staged
)
SELECT product_locale, split, small_version,
       CAST(SUM(is_relevant) AS DOUBLE) AS value
FROM relevance
GROUP BY product_locale, split, small_version
ORDER BY product_locale, split, small_version
