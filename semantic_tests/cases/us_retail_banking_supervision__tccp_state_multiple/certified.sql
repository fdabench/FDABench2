-- Certified metric: state-level card plan offerings (TCCP "State (Multiple)" is a multiple-response field)
WITH staged AS (
    SELECT
        trim("Report Date")                       AS report_date,
        trim("Issued by Top 25 Institution")      AS top25_issuer,
        trim("Institution Name")                  AS institution_name,
        trim("Product Name")                      AS product_name,
        "State (Multiple)"                        AS state_multiple
    FROM fact_cc_terms_survey
),
multi_state_plans AS (
    -- only plans offered in multiple states/territories carry a State (Multiple) list
    SELECT * FROM staged WHERE state_multiple IS NOT NULL
),
state_tokens AS (
    -- RULE: every semicolon-separated state identifier is one offering; blanks are dropped
    SELECT p.report_date, p.top25_issuer, p.institution_name, p.product_name,
           upper(trim(u.tok)) AS state_code
    FROM multi_state_plans p,
         unnest(string_split(p.state_multiple, ';')) AS u(tok)
    WHERE trim(u.tok) <> ''
)
SELECT report_date, top25_issuer, institution_name,
       count(*)::BIGINT AS value
FROM state_tokens
GROUP BY report_date, top25_issuer, institution_name
