-- Certified metric: LAUS annual unemployment rate (percent) by county area and calendar year.
-- Rule (BLS Handbook of Methods, LAUS): rate = unemployed / civilian labor force.
-- An annual rate is the ratio of annual unemployed to annual labor force levels
-- (sum or average of the twelve monthly levels), NOT the mean of the monthly rates.
WITH staged AS (
    -- LAUS series_id layout: 'LA' + seasonal flag + 15-char area code + 3-char measure code
    SELECT
        substr(trim(series_id), 4, 15)        AS area_code,
        right(trim(series_id), 3)             AS measure_code,
        CAST(year AS INTEGER)                 AS year,
        trim(period)                          AS period,
        CAST(value AS DOUBLE)                 AS value
    FROM fact_laus_monthly_ny
),
deduped AS (
    -- one observation per series and month; a re-delivered or backfilled row
    -- replaces an empty (NULL) value
    SELECT * FROM staged
    QUALIFY row_number() OVER (
        PARTITION BY area_code, measure_code, year, period
        ORDER BY (value IS NULL), value) = 1
),
monthly_levels AS (
    -- only the twelve calendar months (drop M13 annual-average rows, if any) and only
    -- the level measures: 004 = unemployed, 006 = civilian labor force.
    -- The published monthly rate (003) is deliberately not used.
    SELECT area_code, year, period, measure_code, value
    FROM deduped
    WHERE period BETWEEN 'M01' AND 'M12'
      AND measure_code IN ('004', '006')
      AND value IS NOT NULL
),
annual_levels AS (
    SELECT
        area_code,
        year,
        sum(value) FILTER (WHERE measure_code = '004')              AS unemployed_total,
        sum(value) FILTER (WHERE measure_code = '006')              AS labor_force_total,
        count(DISTINCT period) FILTER (WHERE measure_code = '004')  AS n_months_unemp,
        count(DISTINCT period) FILTER (WHERE measure_code = '006')  AS n_months_lf
    FROM monthly_levels
    GROUP BY area_code, year
),
complete_years AS (
    -- an annual figure requires all twelve months of both levels
    SELECT * FROM annual_levels
    WHERE n_months_unemp = 12 AND n_months_lf = 12 AND labor_force_total > 0
)
SELECT
    area_code,
    year,
    100.0 * unemployed_total / labor_force_total AS value
FROM complete_years
