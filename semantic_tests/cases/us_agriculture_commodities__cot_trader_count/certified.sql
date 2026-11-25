-- Certified metric: average weekly number of reportable traders per CFTC market per calendar year
-- (Disaggregated COT, futures only, "All" crop years).
WITH staged AS (
    SELECT
        TRIM(cftc_contract_market_code)                                  AS cftc_contract_market_code,
        CAST(TRIM("Report_Date_as_YYYY-MM-DD") AS DATE)                  AS report_date,
        TRIM(FutOnly_or_Combined)                                        AS report_format,
        TRY_CAST(TRIM(Traders_Tot_All) AS BIGINT)                        AS traders_tot_all
    FROM cftc_cot_weekly_disagg
),
market_week AS (
    -- RULE: the market-level reportable-trader count is the published total (Traders_Tot_All),
    -- in which each trader is counted once even if it appears in several long/short/spreading
    -- categories. Category trader counts are NOT summed to obtain the market total.
    SELECT cftc_contract_market_code, report_date, traders_tot_all AS reportable_traders
    FROM staged
    WHERE report_format = 'FutOnly'
      AND traders_tot_all IS NOT NULL
),
certified_metric AS (
    SELECT cftc_contract_market_code,
           CAST(EXTRACT(year FROM report_date) AS VARCHAR) AS report_year,
           AVG(reportable_traders)::DOUBLE                 AS value
    FROM market_week
    GROUP BY 1, 2
)
SELECT cftc_contract_market_code, report_year, value
FROM certified_metric
ORDER BY 1, 2
