CREATE OR REPLACE VIEW fact_defect_investigation AS
SELECT *
FROM read_csv_auto(
  'output/datasets/tables/fact_defect_investigation.csv',
  header=true,
  all_varchar=true
)
WHERE source_file LIKE '%FLAT_INV.txt';

CREATE OR REPLACE VIEW investigation_campaign_link AS
SELECT DISTINCT NULLIF(trim(recall_campaign_number), '') AS campaign_number
FROM fact_defect_investigation
WHERE NULLIF(trim(recall_campaign_number), '') IS NOT NULL;
