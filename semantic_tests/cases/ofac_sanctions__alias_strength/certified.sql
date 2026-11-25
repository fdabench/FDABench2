-- Certified metric: strong-alias screening population (SDN alias rows labelled 'strong')
-- by SDN entity type and alias script. Weak aliases are excluded per the OFAC SDN
-- Advanced FAQ: aliases are explicitly labelled "weak" or "strong".
WITH stg_alias AS (
    SELECT
        CAST(entity_uid AS VARCHAR)            AS entity_uid,
        CAST(alias_uid AS VARCHAR)             AS alias_uid,
        lower(trim(alias_strength))            AS alias_strength,
        COALESCE(trim(alias_script), 'unknown') AS alias_script
    FROM fact_sdn_alias
),
stg_entity AS (
    SELECT CAST(entity_uid AS VARCHAR) AS entity_uid,
           lower(trim(entity_type))    AS entity_type
    FROM fact_sdn_entity
),
strong_aliases AS (
    -- Business rule: only explicitly strong aliases qualify as screening hits.
    SELECT a.*, COALESCE(e.entity_type, 'unknown') AS entity_type
    FROM stg_alias a
    LEFT JOIN stg_entity e USING (entity_uid)
    WHERE a.alias_strength = 'strong'
)
SELECT entity_type, alias_script, CAST(COUNT(*) AS DOUBLE) AS value
FROM strong_aliases
GROUP BY entity_type, alias_script
ORDER BY entity_type, alias_script
