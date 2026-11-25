WITH staged AS (
    SELECT TRIM(state_code) AS state_code,
           CAST(mmwr_year AS VARCHAR) AS mmwr_year,
           surveillance_network
    FROM fact_hospitalization_weekly
),
flusurv_obs AS (
    -- FluSurv-NET hospitalization observations only
    SELECT state_code, mmwr_year
    FROM staged
    WHERE surveillance_network = 'FluSurv-NET'
),
catchment_states AS (
    -- Rule: the FluSurv-NET catchment is the set of states that actually report
    -- (~10% of US population), not every state in dim_state. Keep only real
    -- two-digit state entities; drop the US total, HHS regions and STATE_AGG.
    SELECT DISTINCT o.state_code, o.mmwr_year
    FROM flusurv_obs o
    JOIN dim_state d ON d.state_code = o.state_code
    WHERE regexp_matches(o.state_code, '^[0-9]{2}$')
),
by_year AS (
    SELECT mmwr_year, COUNT(DISTINCT state_code) AS value
    FROM catchment_states
    GROUP BY mmwr_year
),
all_years AS (
    SELECT 'ALL' AS mmwr_year, COUNT(DISTINCT state_code) AS value
    FROM catchment_states
)
SELECT mmwr_year, CAST(value AS DOUBLE) AS value FROM by_year
UNION ALL
SELECT mmwr_year, CAST(value AS DOUBLE) AS value FROM all_years
