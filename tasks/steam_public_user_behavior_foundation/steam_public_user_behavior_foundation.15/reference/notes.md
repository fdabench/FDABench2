# Audit provenance

The review capture is a recent, API-capped sample (15,999 rows; about 800 per app), while `fact_steamspy_metrics` is an independent SteamSpy owner-range estimator (one row per app). They are therefore parallel proxies with different quantities and grains, not directly comparable totals. App-id alignment is complete, but four display names drift between `dim_game` and SteamSpy.

The owner range is computed as parsed `owners_high - owners_low`; four titles tie at the maximum. The public question resolves that tie by lexicographically first title text, yielding the title selected by `gold.py`.

Audit literal search: no task-public file or inbox file contains the complete corrected answer tuple or a copied gold output. Source documentation necessarily names sampled titles and describes owner ranges; those references are provenance, not answer leakage.
