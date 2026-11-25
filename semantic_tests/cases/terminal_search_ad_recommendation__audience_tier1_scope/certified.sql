WITH staged AS (
    -- staging: one row per audience segment, trimmed labels
    SELECT DISTINCT
        trim(unique_id)                          AS segment_id,
        trim(tier_1)                             AS tier_1_label,
        coalesce(nullif(trim(tier_2), ''), '(Purchase Intent root)') AS tier_2_branch
    FROM audience_taxonomy_iab_audience_taxonomy
    WHERE unique_id IS NOT NULL
),
purchase_intent AS (
    -- rule: only segments whose Tier 1 label designates purchase-intent attribution
    -- (Demographic and Interest segments are excluded)
    SELECT segment_id, tier_2_branch
    FROM staged
    WHERE tier_1_label = 'Purchase Intent*'
),
by_branch AS (
    SELECT tier_2_branch AS tier_2, COUNT(DISTINCT segment_id)::DOUBLE AS value
    FROM purchase_intent
    GROUP BY tier_2_branch
),
total AS (
    SELECT 'ALL' AS tier_2, COUNT(DISTINCT segment_id)::DOUBLE AS value
    FROM purchase_intent
)
SELECT tier_2, value FROM by_branch
UNION ALL
SELECT tier_2, value FROM total
