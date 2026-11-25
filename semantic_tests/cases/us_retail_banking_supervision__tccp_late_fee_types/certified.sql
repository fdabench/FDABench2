WITH staged AS (
  SELECT
    trim("Availability of Credit Card Plan")      AS plan_availability,
    trim("Issued by Top 25 Institution")          AS top25_issuer,
    "Late Fee Types"                              AS late_fee_types
  FROM fact_cc_terms_survey
),
late_fee_options AS (
  -- Late Fee Types is a multiple-selection field: options are joined with '; '.
  -- A product has a repeat-late-fee policy whenever the repeat-fee option is one of
  -- the selected options, alone or together with first-fee / policy-detail options.
  SELECT
    plan_availability,
    top25_issuer,
    coalesce(late_fee_types LIKE '%within six billing cycles%', FALSE) AS has_repeat_late_fee
  FROM staged
),
metric AS (
  SELECT
    coalesce(plan_availability, 'ALL') AS plan_availability,
    coalesce(top25_issuer, 'ALL')      AS top25_issuer,
    count(*) FILTER (WHERE has_repeat_late_fee) AS value
  FROM late_fee_options
  GROUP BY GROUPING SETS ((plan_availability, top25_issuer), (plan_availability), (top25_issuer), ())
)
SELECT plan_availability, top25_issuer, CAST(value AS DOUBLE) AS value
FROM metric
ORDER BY plan_availability, top25_issuer
