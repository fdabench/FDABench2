WITH staged AS (
    -- staging: one row per FAA registry record, normalized state, typed dates
    SELECT
        unique_id,
        COALESCE(NULLIF(TRIM(registrant_state), ''), 'UNKNOWN') AS registrant_state,
        CAST(registration_date AS DATE) AS registration_date,
        CAST(expiration_date   AS DATE) AS expiration_date,
        CAST(snapshot_date     AS DATE) AS snapshot_date
    FROM dim_aircraft_registry
),
status AS (
    -- rule (14 CFR 47.40): a certificate expires 7 years after the last day of its issue month;
    -- the authoritative end of validity is the recorded expiration_date, NOT registration_date + 7 years.
    -- Current = expiration_date on/after the snapshot date; missing expiration = status not established -> not current.
    SELECT
        registrant_state,
        CASE WHEN expiration_date IS NOT NULL AND expiration_date >= snapshot_date THEN 1 ELSE 0 END AS is_current
    FROM staged
),
by_state AS (
    SELECT registrant_state, SUM(is_current)::DOUBLE / COUNT(*) AS value
    FROM status GROUP BY registrant_state
),
overall AS (
    SELECT 'ALL' AS registrant_state, SUM(is_current)::DOUBLE / COUNT(*) AS value
    FROM status
)
SELECT registrant_state, value FROM by_state
UNION ALL
SELECT registrant_state, value FROM overall
