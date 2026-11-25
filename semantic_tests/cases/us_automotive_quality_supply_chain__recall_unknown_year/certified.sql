WITH staged AS (
    SELECT
        recall_row_id,
        trim(nhtsa_campaign_number)                         AS campaign_number,
        2000 + CAST(substr(trim(nhtsa_campaign_number), 1, 2) AS INTEGER) AS campaign_year,
        CASE right(trim(recall_type), 1)
            WHEN 'V' THEN 'VEHICLE'
            WHEN 'E' THEN 'EQUIPMENT'
            WHEN 'T' THEN 'TIRE'
            WHEN 'C' THEN 'CHILD_SEAT'
            ELSE 'OTHER'
        END                                                 AS recall_category,
        nullif(trim(model_year), '')                        AS model_year_raw
    FROM fact_recall_campaign
),
known_model_year AS (
    -- Data dictionary: "Vehicle/Equipment Model Year, 9999 If Unknown Or N/A"
    -- The sentinel 9999 is not a model year and is excluded from model-year analyses.
    SELECT *
    FROM staged
    WHERE model_year_raw IS NOT NULL
      AND model_year_raw <> '9999'
)
SELECT
    campaign_year,
    recall_category,
    CAST(count(*) AS DOUBLE) AS value
FROM known_model_year
GROUP BY campaign_year, recall_category
ORDER BY campaign_year, recall_category
