-- Certified metric: NASS corn-for-grain production (bushels) per year, release (final YEAR or forecast vintage) and state.
-- Rule (NASS Pub. 1554): production = expected/realized yield per acre x acres HARVESTED (to be harvested), never acres planted.
WITH staged AS (
    SELECT CAST(year AS INTEGER)            AS year,
           TRIM(reference_period_desc)      AS reference_period,
           TRIM(location_desc)              AS state,
           short_desc,
           unit_desc,
           CAST(Value AS DOUBLE)            AS value_num
    FROM fact_nass_annual_production
    WHERE commodity_desc = 'CORN'
      AND agg_level_desc = 'STATE'
      AND domain_desc = 'TOTAL'
      AND domaincat_desc = 'NOT SPECIFIED'
      AND (reference_period_desc = 'YEAR' OR reference_period_desc LIKE 'YEAR - % FORECAST')
      AND Value IS NOT NULL
),
harvested_area AS (            -- acreage basis: grain acres harvested / to be harvested (NOT 'CORN - ACRES PLANTED')
    SELECT year, reference_period, state, MAX(value_num) AS acres_harvested
    FROM staged
    WHERE short_desc = 'CORN, GRAIN - ACRES HARVESTED' AND unit_desc = 'ACRES'
    GROUP BY year, reference_period, state
),
grain_yield AS (               -- same-release grain yield in bushels per acre
    SELECT year, reference_period, state, MAX(value_num) AS yield_bu_per_acre
    FROM staged
    WHERE short_desc = 'CORN, GRAIN - YIELD, MEASURED IN BU / ACRE' AND unit_desc = 'BU / ACRE'
    GROUP BY year, reference_period, state
),
state_production AS (          -- yield x harvested acres, computed per state before aggregation
    SELECT h.year, h.reference_period, h.state,
           h.acres_harvested * y.yield_bu_per_acre AS production_bu
    FROM harvested_area h
    JOIN grain_yield y USING (year, reference_period, state)
),
all_states AS (
    SELECT year, reference_period, 'ALL STATES' AS state, SUM(production_bu) AS production_bu
    FROM state_production
    GROUP BY year, reference_period
)
SELECT CAST(year AS VARCHAR) AS year, reference_period, state, production_bu AS value FROM state_production
UNION ALL
SELECT CAST(year AS VARCHAR), reference_period, state, production_bu FROM all_states
ORDER BY 1, 2, 3
