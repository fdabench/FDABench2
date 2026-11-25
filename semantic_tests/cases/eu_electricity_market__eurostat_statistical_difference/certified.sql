WITH staged AS (
    -- staging: annual Eurostat energy balance rows, values cast to numbers
    SELECT
        country_iso2,
        year,
        siec,
        unit,
        nrg_bal,
        TRY_CAST(value_terajoule AS DOUBLE) AS value_tj
    FROM regulation_eurostat
    WHERE freq = 'A'
),
coal_products AS (
    -- scope of the rule: the Annual Coal Questionnaire's primary coal products.
    -- For these, Eurostat GIC = questionnaire "Inland consumption (calculated)"
    -- (production + other sources + imports - exports - bunkers +/- stock changes);
    -- derived coal products and other fuels follow other balance identities (transformation output etc.).
    SELECT * FROM (VALUES
        ('C0110'),  -- anthracite
        ('C0121'),  -- coking coal
        ('C0129'),  -- other bituminous coal
        ('C0210'),  -- sub-bituminous coal
        ('C0220')   -- lignite
    ) AS t(siec)
),
tj_balance AS (
    -- one reporting unit only: terajoules (GWH / KTOE rows of the same flows are excluded)
    SELECT s.*
    FROM staged s
    JOIN coal_products p USING (siec)
    WHERE s.unit = 'TJ'
      AND s.nrg_bal IN ('GIC', 'FC_E', 'TI_E', 'NRG_E', 'DL')
),
components AS (
    SELECT
        country_iso2,
        year,
        siec,
        SUM(value_tj) FILTER (WHERE nrg_bal = 'GIC') AS inland_consumption_calculated,
        -- observed gross consumption: final ENERGY consumption (non-energy use is not part of it),
        -- transformation sector, energy sector, distribution losses
        COALESCE(SUM(value_tj) FILTER (WHERE nrg_bal = 'FC_E'), 0)  AS final_energy_consumption,
        COALESCE(SUM(value_tj) FILTER (WHERE nrg_bal = 'TI_E'), 0)  AS transformation_input,
        COALESCE(SUM(value_tj) FILTER (WHERE nrg_bal = 'NRG_E'), 0) AS energy_sector_use,
        COALESCE(SUM(value_tj) FILTER (WHERE nrg_bal = 'DL'), 0)    AS distribution_losses
    FROM tj_balance
    GROUP BY country_iso2, year, siec
),
statistical_difference AS (
    -- statistical difference = inland consumption (calculated) - observed gross consumption
    SELECT
        country_iso2,
        year,
        siec,
        inland_consumption_calculated
          - (final_energy_consumption + transformation_input + energy_sector_use + distribution_losses) AS value
    FROM components
    WHERE inland_consumption_calculated IS NOT NULL
)
SELECT country_iso2, year, siec, value
FROM statistical_difference
ORDER BY country_iso2, year, siec
