WITH staged AS (
  SELECT
    "Institution Name"                                   AS institution_name,
    "Periodic Fee Type"                                  AS periodic_fee_type,
    coalesce(try_cast("Annual Fee"  AS DOUBLE), 0.0)     AS annual_fee_amt,
    coalesce(try_cast("Monthly Fee" AS DOUBLE), 0.0)     AS monthly_fee_amt,
    coalesce(try_cast("Weekly Fee"  AS DOUBLE), 0.0)     AS weekly_fee_amt
  FROM fact_cc_terms_survey
),
annualized AS (
  -- Rule: Periodic Fee Type cadence -- annual charged once, monthly 12x, weekly 52x per year
  SELECT
    institution_name,
    annual_fee_amt * 1 + monthly_fee_amt * 12 + weekly_fee_amt * 52 AS annualized_periodic_fee
  FROM staged
)
SELECT
  institution_name AS "Institution Name",
  sum(annualized_periodic_fee) AS value
FROM annualized
GROUP BY institution_name
