-- Certified metric: managed-money long positions as a percent of open interest,
-- CFTC disaggregated COT, futures-only report.
-- Rule (CFTC COT explanatory notes): futures-only percents are calculated against
-- TOTAL open interest (Open_Interest_All), not against reportable positions.
WITH staged AS (
    SELECT
        "Report_Date_as_YYYY-MM-DD"                                  AS report_date,
        TRIM(Market_and_Exchange_Names)                              AS market,
        TRIM(FutOnly_or_Combined)                                    AS report_type,
        TRY_CAST(TRIM(Open_Interest_All) AS BIGINT)                  AS open_interest_all,
        TRY_CAST(TRIM(M_Money_Positions_Long_All) AS BIGINT)         AS m_money_long_all,
        TRY_CAST(TRIM(Tot_Rept_Positions_Long_All) AS BIGINT)        AS tot_rept_long_all,
        TRY_CAST(TRIM(Tot_Rept_Positions_Short_All) AS BIGINT)       AS tot_rept_short_all
    FROM cftc_cot_weekly_disagg
),
futures_only AS (
    -- futures-only report rows with a usable open-interest base
    SELECT *
    FROM staged
    WHERE report_type = 'FutOnly'
      AND open_interest_all > 0
      AND tot_rept_long_all + tot_rept_short_all > 0
),
aggregated AS (
    -- sum numerator and TOTAL open interest first, then divide (ratio of sums)
    SELECT
        COALESCE(report_date, 'ALL')                  AS report_date,
        COALESCE(market, 'ALL')                       AS market,
        SUM(m_money_long_all)::DOUBLE                 AS m_money_long,
        SUM(open_interest_all)::DOUBLE                AS total_open_interest
    FROM futures_only
    GROUP BY GROUPING SETS ((report_date, market), (report_date), ())
)
SELECT
    report_date,
    market,
    m_money_long / total_open_interest * 100 AS value
FROM aggregated
