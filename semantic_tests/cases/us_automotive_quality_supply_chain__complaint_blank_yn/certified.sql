WITH staged AS (
    SELECT
        odi_number,
        trim(make) AS make,
        CAST(substr(received_month, 1, 4) AS INTEGER) AS received_year,
        nullif(lower(trim(CAST(crash AS VARCHAR))), '') AS crash_raw
    FROM fact_consumer_complaint
    WHERE odi_number IS NOT NULL
),
dedup AS (
    SELECT * FROM staged
    QUALIFY row_number() OVER (PARTITION BY odi_number ORDER BY crash_raw NULLS LAST) = 1
),
classified AS (
    -- Rule (complaint dictionary): previously blank Y/N fields such as crash show as N.
    -- A blank crash indicator therefore counts as "no crash", not as missing.
    SELECT
        make,
        received_year,
        CASE
            WHEN coalesce(crash_raw, 'false') IN ('false', 'n', 'no') THEN 'N'
            ELSE 'Y'
        END AS crash_flag
    FROM dedup
)
SELECT
    make,
    received_year,
    CAST(count(*) AS DOUBLE) AS value
FROM classified
WHERE crash_flag = 'N'
GROUP BY make, received_year
ORDER BY make, received_year
