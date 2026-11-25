-- Supplied pipeline copy.  This projection is intentionally broken: the
-- recursive glob unions every table CSV into the investigation view, and the
-- campaign-link view counts repeated denormalized rows.
CREATE OR REPLACE VIEW fact_defect_investigation AS
SELECT *
FROM read_csv_auto(
  'output/datasets/tables/**/*.csv',
  union_by_name=true,
  all_varchar=true
);

CREATE OR REPLACE VIEW investigation_campaign_link AS
SELECT recall_campaign_number AS campaign_number
FROM fact_defect_investigation
WHERE recall_campaign_number IS NOT NULL
  AND trim(recall_campaign_number) <> '';
