-- Certified metric: distinct recall campaigns linked to NHTSA defect investigations, by investigation opened year.
-- Rule (investigation_dictionary.txt): CAMPNO is the recall campaign identifier used to link to the recalls database,
-- so linked campaigns are counted DISTINCTLY, not once per denormalized model-year/component investigation row.
WITH staged AS (            -- staging: only investigation records of the mixed source view, cleaned keys
    SELECT
        investigation_row_id,
        action_number,
        COALESCE(SUBSTR(TRIM(opened_date), 1, 4), 'UNKNOWN') AS opened_year,
        NULLIF(TRIM(recall_campaign_number), '')             AS campno
    FROM fact_defect_investigation
    WHERE investigation_row_id IS NOT NULL
),
linked AS (                 -- rule: an investigation-to-recall link exists only where CAMPNO is present
    SELECT opened_year, campno
    FROM staged
    WHERE campno IS NOT NULL
)
SELECT                      -- rule: count each recall campaign once (distinct CAMPNO), per year and overall
    CASE WHEN GROUPING(opened_year) = 1 THEN 'ALL' ELSE opened_year END AS opened_year,
    COUNT(DISTINCT campno)::DOUBLE AS value
FROM linked
GROUP BY GROUPING SETS ((opened_year), ())
