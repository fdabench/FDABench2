-- Certified metric: all-FHV trip records per reporting month.
-- Rule: since 2019 the high-volume FHV companies (Uber, Lyft, Juno, Via) are published in a
-- separate HVFHS dataset, so the all-FHV trip base = standard FHV records + HVFHS records.
WITH stg_fhv AS (            -- standard FHV trip records (non-high-volume bases)
    SELECT report_year_month, 'FHV' AS service_class
    FROM "output/datasets/trip_event/raw/fhv/*.parquet"
),
stg_hvfhs AS (               -- high-volume FHV trip records, split out since 2019
    SELECT report_year_month, 'HVFHS' AS service_class
    FROM "output/datasets/trip_event/raw/fhvhv/*.parquet"
),
all_fhv AS (                 -- rule: the all-FHV population combines both published classes
    SELECT * FROM stg_fhv
    UNION ALL
    SELECT * FROM stg_hvfhs
)
SELECT report_year_month,
       CAST(COUNT(*) AS DOUBLE) AS value
FROM all_fhv
GROUP BY report_year_month
