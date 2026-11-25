-- Certified metric: New York State congestion surcharge collected by yellow taxis, per reporting month.
-- Rule (TLC yellow data dictionary): congestion_surcharge is the "Total amount collected in trip for NYS
-- congestion surcharge". The MTA Congestion Relief Zone toll (cbd_congestion_fee, populated from 2025-01)
-- is a separate charge and is NOT part of this metric. Refund rows (negative amounts) are kept (signed total).
WITH staging AS (
    SELECT report_year_month,
           CAST(congestion_surcharge AS DOUBLE) AS nys_congestion_surcharge,
           CAST(cbd_congestion_fee   AS DOUBLE) AS mta_cbd_congestion_fee   -- staged for lineage only
    FROM "output/datasets/trip_event/raw/yellow/*.parquet"
),
nys_surcharge_only AS (
    -- the rule: measure the NYS surcharge alone; the MTA CBD fee is deliberately left out
    SELECT report_year_month, nys_congestion_surcharge
    FROM staging
    WHERE nys_congestion_surcharge IS NOT NULL
)
SELECT report_year_month,
       SUM(nys_congestion_surcharge) AS value
FROM nys_surcharge_only
GROUP BY report_year_month
