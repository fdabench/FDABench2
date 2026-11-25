-- Certified metric: residence-based (LAUS) employment by New York county and month.
-- Rule: county "employment" is the LAUS household/residence-based employed count
-- (series measure 05), NOT QCEW establishment (place-of-work) jobs.
WITH laus_staged AS (
    SELECT
        trim(series_id)                       AS series_id,
        substr(trim(series_id), 1, 3)         AS series_prefix,   -- 'LAU' = not seasonally adjusted LAUS
        right(trim(series_id), 2)             AS measure_code,
        report_month,
        period,
        CAST(value AS DOUBLE)                 AS value,
        footnote_codes
    FROM fact_laus_monthly_ny
),
series_area AS (
    SELECT trim(series_id) AS series_id, laus_area_code, county_fips
    FROM xw_laus_series_area
    WHERE laus_area_type_prefix = 'CN'
),
county AS (
    SELECT county_fips, county_name FROM xw_ny_county_fips
),
resident_employment AS (
    -- the rule: residence-based employed persons (measure 05), monthly periods only,
    -- unpublished cells (NULL / footnote X) are missing, not zero
    SELECT c.county_name, l.report_month, l.value
    FROM laus_staged l
    JOIN series_area s ON s.series_id = l.series_id
    JOIN county c      ON c.county_fips = s.county_fips
    WHERE l.series_prefix = 'LAU'
      AND l.measure_code = '05'
      AND l.period BETWEEN 'M01' AND 'M12'
      AND l.value IS NOT NULL
)
SELECT county_name, report_month, SUM(value) AS value
FROM resident_employment
GROUP BY county_name, report_month
