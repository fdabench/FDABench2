# Data spaces

Fifteen data spaces built from public data. Each directory here holds the operational assets an analyst works with:
`docs_schema/` (table inventory, entity diagram), `pipelines/` (the views and ETL code), `modeling.yaml` and
`sources.yaml`. The data is on Hugging Face ([FDABench2 data spaces](https://huggingface.co/datasets/DataInternSubmission/DataIntern-DataSpaces));
`scripts/get_data.sh` downloads it and links each space in as `output/`:

```
output/datasets/     raw and curated files (parquet, csv, xlsx)
output/documents/    reference documents (pdf, html, markdown)
output/duckdb/<space>.duckdb   views resolve paths relative to the space directory
output/schema/       column-level schema files
```

The data spaces take 68 GB in all.
