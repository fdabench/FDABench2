WITH staged AS (
  SELECT
    recall_row_id,
    nhtsa_campaign_number,
    upper(trim(recall_type)) AS recall_type_code,
    '20' || substr(trim(nhtsa_campaign_number), 1, 2) AS campaign_year
  FROM fact_recall_campaign
),
vehicle_scope AS (
  -- Part 573 report type: code suffix V = vehicle; E (equipment), T (tire), C (child restraint) are out of scope
  SELECT *
  FROM staged
  WHERE right(recall_type_code, 1) = 'V'
),
by_year AS (
  SELECT campaign_year, count(*) AS value FROM vehicle_scope GROUP BY campaign_year
),
all_years AS (
  SELECT 'ALL' AS campaign_year, count(*) AS value FROM vehicle_scope
)
SELECT campaign_year, CAST(value AS DOUBLE) AS value FROM by_year
UNION ALL
SELECT campaign_year, CAST(value AS DOUBLE) AS value FROM all_years
