# Multimodal extraction notes

The controlling source is `output/documents/methodology/mortgage_data_methodology/raw/hmda_filing_instructions_guide_2024.pdf` in the mounted scenario workspace. I read the page text directly (rather than relying on a press summary).

| Source location | Extracted rule | Join to data |
|---|---|---|
| §(2-11) Paragraph 4(a)(8)(i), PDF p.61 (printed footer p.60) | `action_taken` code 1 — Loan originated | Filter `fact_hmda_applications.action_taken = '1'` |
| §(2-11) Paragraph 4(a)(8)(i), PDF p.61 (printed footer p.60) | `action_taken` code 2 — Application approved but not accepted | Keep as comparison-only; do not classify as originated |

The annual population join is `try_cast(activity_year AS INTEGER) = 2024` in the gold query. The resulting code-1 count is recomputed from DuckDB on every run.
