WITH staging AS (
    -- US national, all-ages / all-sex / all-race RSV-NET weekly series; rates arrive as text
    SELECT
        CAST(season AS VARCHAR)       AS season,
        CAST(mmwr_year AS INTEGER)    AS mmwr_year,
        CAST(mmwr_week AS INTEGER)    AS mmwr_week,
        TRIM(rate_type)               AS rate_type,
        TRY_CAST(weekly_rate AS DOUBLE) AS weekly_rate
    FROM fact_hospitalization_weekly
    WHERE source_id = 'cdc_resp_net_rsv'
      AND pathogen_code = 'RSV'
      AND surveillance_network = 'RSV-NET'
      AND state_code = 'US'
      AND age_group_code = 'Overall'
      AND sex = 'Overall'
      AND race_eth = 'Overall'
),
crude_rates AS (
    SELECT * FROM staging
    WHERE rate_type IN ('Observed', 'Estimated')
      AND weekly_rate IS NOT NULL
),
one_rate_per_week AS (
    -- Documented rule: for the most recent weeks, CDC's Nowcast ('Estimated') rate is the
    -- estimate of the week's rate while reports are still coming in. It REPLACES the
    -- incomplete 'Observed' value of that week; weeks without a Nowcast use 'Observed'.
    -- Exactly one rate per MMWR week is kept.
    SELECT season, mmwr_year, mmwr_week, rate_type, weekly_rate
    FROM crude_rates
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY season, mmwr_year, mmwr_week
        ORDER BY CASE rate_type WHEN 'Estimated' THEN 0 ELSE 1 END
    ) = 1
),
by_season AS (
    SELECT season, SUM(weekly_rate) AS value FROM one_rate_per_week GROUP BY season
),
all_seasons AS (
    SELECT 'ALL' AS season, SUM(weekly_rate) AS value FROM one_rate_per_week
)
SELECT season, value FROM by_season
UNION ALL
SELECT season, value FROM all_seasons
