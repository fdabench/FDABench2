You are auditing a data agent's failed run on an enterprise data-analysis benchmark. The agent works over a data workspace (DuckDB database, files, documents) and must return a JSON answer. This run FAILED the deterministic checks. Classify the failure into exactly ONE class.

Scenario: {regime}. Learning condition: {context}

Classes:
- substitution: the agent reused the right procedure but carried a concrete value (month, region, roster, threshold, count, code list) from the previous request or from its experience into this request without re-deriving it for this request.
- not_applied: the experience or the previous run contained the data semantic or rule this request depends on (a column meaning, an encoding, a filter, a definition), but the agent did not apply it and computed with the naive definition.
- stale_rule: the agent applied a rule that no longer holds for this request (the condition changed, or the rule covers a different population, source or period than the one asked about).
- scope: wrong population, filter, denominator, time window, join or aggregation that is unrelated to the experience given (the agent would have failed cold the same way).
- delivery: the computation is right or nearly right but the field name, unit, rounding, sign, format or file location is wrong, or the answer file is missing although the work was done.
- execution: tool or environment errors, timeout, or the agent gave up before computing.

Use the failing checks (got vs expected) as the primary evidence, the fingerprint hits (which known wrong values the answer matched) as secondary evidence, and the final report and command trace to see what the agent actually did. Be concrete: name the value or rule involved.

Return STRICT JSON: {{"class": "<one of substitution|not_applied|stale_rule|scope|delivery|execution>", "confidence": <0-1>, "evidence": "<=40 words, name the field, value or rule>"}}

## Request
{question}

## Experience given to the agent
{experience}

## Failing checks
{failures}

## Fingerprint hits (known wrong values the answer matched)
{traps}

## Agent's answer file
{answer}

## Agent's final report
{report}

## Command trace (bash commands the agent ran, in order)
{trace}
