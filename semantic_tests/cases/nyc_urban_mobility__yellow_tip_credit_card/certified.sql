WITH staged AS (
    SELECT
        substr(report_year_month, 1, 4)        AS report_year,
        CAST(payment_type AS INTEGER)          AS payment_type,
        CAST(tip_amount AS DOUBLE)             AS tip_amount
    FROM "output/datasets/trip_event/raw/yellow/*.parquet"
),
credit_card_trips AS (
    -- Rule: tip_amount is only populated for credit-card tips (payment_type = 1);
    -- cash and other payment types carry no tip information and are excluded.
    SELECT report_year, tip_amount
    FROM staged
    WHERE payment_type = 1
),
by_year AS (
    SELECT report_year, AVG(tip_amount) AS value
    FROM credit_card_trips
    GROUP BY report_year
),
all_years AS (
    SELECT 'ALL' AS report_year, AVG(tip_amount) AS value
    FROM credit_card_trips
)
SELECT report_year, value FROM by_year
UNION ALL
SELECT report_year, value FROM all_years
ORDER BY report_year
