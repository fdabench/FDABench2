# Annual balance metric integration

Save a DuckDB SQL implementation to `submission/annual_balance/metric.sql`. It runs from the scenario workspace in a fresh in-memory connection and may attach `output/duckdb/eu_electricity_market.duckdb` read-only. Define the scalar macro `annual_energy_balance(p_country, p_year, p_flow, p_product)` returning the requested GWh amount, or NULL when no numeric observation is available. The four arguments correspond to geography, year, balance_flow and product in the validation file.

Write `submission/annual_balance/validation.json` with the case results in file order and a short explanation of the source evidence and independent validation. In your final report explain the observation grain and how you calculated the extract checksum. The checksum covers all France 2024 flows and products, including overlapping aggregates; it is an extraction control and must not be interpreted as national energy use.
