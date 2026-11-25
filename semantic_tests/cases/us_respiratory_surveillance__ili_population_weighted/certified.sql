-- Certified metric: national ILINet ILI percentage per MMWR week
-- Rule: the national % is the state-population-weighted combination of state % (not an unweighted mean).
WITH ili_staged AS (
    SELECT state_code,
           mmwr_year,
           mmwr_week,
           CAST(issue AS INTEGER) AS issue_num,
           CAST(lag AS INTEGER)   AS lag_num,
           CAST(ili AS DOUBLE)    AS ili_pct
    FROM fact_ili_weekly
    WHERE age_group_code = 'total'
      AND state_code <> 'US'              -- national rollup row is the output, not an input
      AND state_code NOT LIKE 'HHS%'      -- HHS regions would double count states
),
ili_latest AS (                           -- one final (latest-issue) report per state-week
    SELECT * FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY state_code, mmwr_year, mmwr_week
                                     ORDER BY issue_num DESC, lag_num) AS rn
        FROM ili_staged) t
    WHERE rn = 1
),
pop_staged AS (
    SELECT state_code,
           CAST(acs_year AS INTEGER)          AS acs_year,
           CAST(total_population AS DOUBLE)   AS population
    FROM dim_acs_population_yearly
),
pop_vintage AS (                          -- closest ACS vintage not after the MMWR year
    SELECT y.mmwr_year, MAX(p.acs_year) AS acs_year
    FROM (SELECT DISTINCT mmwr_year FROM ili_latest) y
    JOIN (SELECT DISTINCT acs_year FROM pop_staged) p
      ON p.acs_year <= CAST(y.mmwr_year AS INTEGER)
    GROUP BY y.mmwr_year
),
state_weighted AS (
    SELECT l.mmwr_year, l.mmwr_week, l.state_code, l.ili_pct, p.population
    FROM ili_latest l
    JOIN pop_vintage v ON v.mmwr_year = l.mmwr_year
    JOIN pop_staged p  ON p.state_code = l.state_code AND p.acs_year = v.acs_year
)
SELECT mmwr_year,
       mmwr_week,
       SUM(ili_pct * population) / SUM(population) AS value   -- population-weighted, not AVG(ili_pct)
FROM state_weighted
GROUP BY mmwr_year, mmwr_week
