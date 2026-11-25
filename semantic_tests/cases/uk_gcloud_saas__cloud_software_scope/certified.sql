WITH staged_service AS (
    -- staging: one row per catalogue service listing, normalised identifiers
    SELECT
        lower(trim(framework_id))  AS framework_id,
        trim(supplier_name)        AS supplier_name,
        lower(trim(lot))           AS lot_norm,
        trim(service_id)           AS service_id
    FROM dim_service
    WHERE service_id IS NOT NULL AND trim(service_id) <> ''
),
cloud_software_scope AS (
    -- Rule: a service is cloud software iff the framework lists it under Lot 2: Cloud software
    -- (applications accessed over the internet and hosted in the cloud). Scope is the lot
    -- assignment, NOT whether the service name or description mentions 'software'.
    SELECT DISTINCT framework_id, supplier_name, service_id
    FROM staged_service
    WHERE lot_norm = 'lot 2: cloud software'
)
SELECT framework_id, supplier_name, COUNT(DISTINCT service_id)::DOUBLE AS value
FROM cloud_software_scope
GROUP BY framework_id, supplier_name
