# Semantic Tests

Semantic tests check whether an analysis follows the business rules of a data space.
They are built on the FDABench2 data spaces and are released alongside the benchmark.
They are not part of the FDABench2 workloads: no query, reference program, grading item or result of FDABench2 depends on them.
Definitions that queries of the hidden Lite test set also use are left out, except the yellow-taxi tip rule (`nyc_urban_mobility__yellow_tip_credit_card`), which the public TLC data dictionary states.

## Contents

| | count |
|---|---|
| cases (one documented definition each) | 104 |
| test changes | 549 |
| semantic cards | 104 |
| questions | 343 (165 ad-hoc, 86 latent, 92 control), for 97 cases |

`index.json` lists every case with its data space, definition id and counts.

```
semantic_tests/
├── cases/<case>/
│   ├── case.json        the documented rule, its source quote and document (`doc_url` when the data spaces do not redistribute it), the tables and the key columns
│   ├── certified.sql    the certified computation of the metric on the real data
│   ├── tests.json       small legal insertions and the expected effect on the certified metric
│   └── later_data/      changes that model data arriving later, with a description and SQL
├── cards/<case>.json    the semantic card: metric, grain, rules with their common misreadings
├── questions/<case>.json new questions with gold SQL and a plausible wrong SQL
└── index.json
```

## Cases

Each case starts from one definition in the data space documents, for example "the HMDA debt-to-income ratio is reported as a percentage, not as a unitless fraction".
`certified.sql` computes the metric of the definition and returns one value per key (for example per `activity_year`).

Each entry of `tests.json` is one test:

- `changes`: SQL statements that insert rows into the base tables;
- `kind`: `invariance` (307 tests: the certified metric does not change) or `shift` (242 tests: it changes);
- `expected_diff`: for a shift, the certified value of each changed key as `[before, after]`, obtained by running `certified.sql` before and after the change. It is empty for an invariance.

An analysis that follows the rule reacts to a change the same way as `certified.sql`.

## Cards

A card states the rules of one metric in words: the definition, the unit, the grain, each rule with its common misreading, and the code fragments that implement the rule.
`check` records the round trip: a fresh session rebuilt the metric from the card alone, and the result was compared with `certified.sql` on the current data and on every test.

## Questions

Questions were written from the documented rule by a different model from the one that built the cases.
A gold answer is kept only when three sources agree: two independent models and the certified computation.

- `adhoc`: the rule applies and the answer is not a single metric value;
- `latent`: the rule applies but the current data hides a wrong analysis, which shows on `heldout` (data arriving later);
- `control`: no rule of the case applies.

Each question has `gold` SQL and its value on the current data (`gold_base`) and after `heldout` (`gold_held`), plus a plausible wrong SQL (`naive`) with the reason it is wrong.

## Running

Paths use `${DATA_ROOT}`, the `data_spaces` directory after `scripts/get_data.sh`.
The databases are `${DATA_ROOT}/<space>/output/duckdb/<space>.duckdb`.

```python
import duckdb, json, os
case = json.load(open("semantic_tests/cases/us_mortgage__dti_percent/case.json"))
db = case["db"].replace("${DATA_ROOT}", os.environ["DATA_ROOT"])
con = duckdb.connect(db, read_only=True)
print(con.execute(open("semantic_tests/cases/us_mortgage__dti_percent/certified.sql").read()).fetchall())
```

Apply the `changes` of a test to a writable copy, or to temporary tables that shadow the base tables, never to the released data.
