-- Certified metric: New York JOLTS year-end job openings level (thousands), by seasonal adjustment and year.
-- Rule (BLS JOLTS handbook): job openings are a point-in-time STOCK measured on the last business day of the
-- month; annual estimates are not calculated. The annual figure is therefore the December (M12) stock,
-- never a sum (or accumulation) of the monthly levels.
WITH series AS (                -- statewide, all-industry, all-size job-openings LEVEL series
    SELECT trim(series_id) AS series_id, seasonal
    FROM dim_jolts_series_ny
    WHERE dataelement_code = 'JO'
      AND ratelevel_code = 'L'
      AND state_code = '36' AND industry_code = '000000'
      AND area_code = '00000' AND sizeclass_code = '00'
),
staged AS (                     -- monthly observations only; cast and clean
    SELECT trim(f.series_id) AS series_id, CAST(f.year AS INTEGER) AS year,
           f.period, CAST(f.value AS DOUBLE) AS value
    FROM fact_jolts_state_monthly_ny f
    WHERE f.period BETWEEN 'M01' AND 'M12' AND f.value IS NOT NULL
),
monthly_stock AS (              -- one value per series-month (the extract carries a copy per BLS source file)
    SELECT s.seasonal, st.year, st.period, max(st.value) AS openings_level
    FROM staged st JOIN series s USING (series_id)
    GROUP BY s.seasonal, st.year, st.period
),
year_end_stock AS (             -- stock rule: the year's figure is the last-business-day level of December
    SELECT seasonal, year, openings_level AS value
    FROM monthly_stock
    WHERE period = 'M12'
)
SELECT seasonal, year, value
FROM year_end_stock
ORDER BY seasonal, year
