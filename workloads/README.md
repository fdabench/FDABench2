# Workloads

* `manifest.json` — `evaluated`: the 742 queries; `scenario`: the scenario of each query (`procedural_reuse`, `data_space_understanding`,
  `data_space_changes`, `background`); `masked`: the 142 Lite queries of the hidden test set; `background`: further tasks used in workloads.
* `chains.json` — 37 same-session chains: `{chain_id, space, tasks: [three requests sharing one procedure]}`.
* `understanding_events.json` — 64 events: `{event_id, space, knowledge, source, targets, unrelated}`; `source` is the task whose solution
  reveals `knowledge`, `targets` depend on it, `unrelated` are matched tasks that do not.
* `revision_events.json` — 19 data space change tests: `{event_id, space, change_date, old_rule, new_rule, evidence, P, C, N, K, wrong_fingerprint}`; P are tasks
  solved under the old rule, C the query at the change point, N the queries after it, K the query about the period before the change,
  `wrong_fingerprint` the answers the outdated rule gives.
* `long_sequences.json` — 6 sequences of one routine: six observed requests, then three or four held out.
* `lite.json` — the units of the Lite tier: 193 queries in 49 tests (9 chains, 5 long sequences, 27 understanding events,
  8 data space change tests). The queries of an understanding event are its source and its targets.
* `examples/us_mortgage.workflow.json` — one workload in request order (a team's requests over several months): each request's position, role (source, repeat, uses_knowledge, routine_observed, routine_held_out, background) and the knowledge it contains or needs. The other workloads are built the same way from the files above.
* `prices.json` — list prices used for cost, USD per million tokens (uncached input, cached input, output).
