-- Certified metric: average signed (netted) hourly physical cross-border flow, MW,
-- per exporting country, partner country and calendar year (ENTSO-E: "Average netted values (in MW)").
WITH raw_flows AS (
    SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_at_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_be_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_de_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_es_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_fr_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_it_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_nl_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_no_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_pl_3
    UNION ALL SELECT country_from_iso2, country_to_iso2, partner_label_raw, ts_utc, net_flow_mw, year FROM energycharts_se_3
),
staged AS (
    SELECT
        country_from_iso2,                   -- ISO-2 codes are already clean upper-case
        country_to_iso2,
        ts_utc,                             -- ISO-8601 UTC hour string ('YYYY-MM-DDTHH:00:00Z')
        CAST(year AS INTEGER)               AS year,
        CAST(net_flow_mw AS DOUBLE)         AS net_flow_mw
    FROM raw_flows
    WHERE net_flow_mw IS NOT NULL
      AND country_to_iso2 <> 'XX'            -- 'sum' row is an all-border aggregate, not a partner border
      AND partner_label_raw <> 'sum'
),
hourly AS (
    -- one netted value per border-direction and hour (source repeats each hour)
    SELECT country_from_iso2, country_to_iso2, year,
           ts_utc                      AS hour_utc,  -- values are hour-stamped
           AVG(net_flow_mw)            AS net_flow_mw   -- signed: reversals offset, NOT abs()
    FROM staged
    GROUP BY ALL
)
SELECT country_from_iso2, country_to_iso2, CAST(year AS VARCHAR) AS year,
       AVG(net_flow_mw) AS value                        -- average of signed netted hourly MW
FROM hourly
GROUP BY ALL
