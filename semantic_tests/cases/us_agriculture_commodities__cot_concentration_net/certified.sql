-- Certified metric: average 4-largest-trader LONG concentration (% of open interest), NET basis,
-- per market and report year, futures-only COT disaggregated report.
-- Rule (CFTC COT explanatory notes): "Net Position" ratios are computed after offsetting each
-- trader's equal long and short positions, so the certified ratio is the Net (not Gross) column.
WITH staged_base AS (
    -- warehouse table of weekly COT disaggregated releases
    SELECT
        TRIM(Market_and_Exchange_Names)                              AS market,
        TRIM(cftc_contract_market_code)                              AS contract_code,
        CAST(TRIM("Report_Date_as_YYYY-MM-DD") AS DATE)              AS report_date,
        TRIM(FutOnly_or_Combined)                                    AS report_type,
        TRY_CAST(TRIM(Conc_Net_LE_4_TDR_Long_All)   AS DOUBLE)       AS conc_net_4_long,
        TRY_CAST(TRIM(Conc_Gross_LE_4_TDR_Long_All) AS DOUBLE)       AS conc_gross_4_long
    FROM cftc_cot_weekly_disagg
),
staged_feed AS (
    -- collected feed: only releases not yet loaded into the warehouse table
    SELECT
        TRIM(v.market_and_exchange_names)                            AS market,
        TRIM(v.cftc_contract_market_code)                            AS contract_code,
        CAST(TRIM(v.report_date_as_yyyy_mm_dd) AS DATE)              AS report_date,
        TRIM(v.futonly_or_combined)                                  AS report_type,
        CAST(v.conc_net_le_4_tdr_long_all   AS DOUBLE)               AS conc_net_4_long,
        CAST(v.conc_gross_le_4_tdr_long_all AS DOUBLE)               AS conc_gross_4_long
    FROM fact_cot_disaggregated_weekly v
    WHERE NOT EXISTS (
        SELECT 1 FROM staged_base b
        WHERE b.contract_code = TRIM(v.cftc_contract_market_code)
          AND b.report_date   = CAST(TRIM(v.report_date_as_yyyy_mm_dd) AS DATE)
          AND b.report_type   = TRIM(v.futonly_or_combined)
    )
),
staged AS (
    SELECT * FROM staged_base
    UNION ALL
    SELECT * FROM staged_feed
),
rule_net_basis AS (
    -- business rule: use the net-position ratio (long and short of the same trader offset first);
    -- the gross ratio is NOT a substitute
    SELECT market, report_date, CAST(EXTRACT(year FROM report_date) AS VARCHAR) AS year,
           conc_net_4_long AS conc_4_long
    FROM staged
    WHERE report_type = 'FutOnly'
      AND conc_net_4_long IS NOT NULL
),
by_market_year AS (
    SELECT market, year, AVG(conc_4_long) AS value
    FROM rule_net_basis
    GROUP BY market, year
),
overall AS (
    SELECT 'ALL' AS market, 'ALL' AS year, AVG(conc_4_long) AS value
    FROM rule_net_basis
)
SELECT market, year, value FROM by_market_year
UNION ALL
SELECT market, year, value FROM overall
