# Harness runners

Every harness exposes the same two entry points:

```
harnesses/<name>/solve.sh <task_id> <solve_dir> [--experience FILE] [--duties FILE] [--meta k=v ...]
harnesses/<name>/chain.sh <out_root> <seed> <task_id_1> <task_id_2> [...]
```

`solve.sh` leaves in `<solve_dir>`: `prompt.md`, the harness log, `last.md` (the agent's final report),
`submission/answer.json`, `record.json` (the graded record) and `cost.json` (tokens and USD). It prints the record as its
last line and exits 0; exit 75 means the model gateway refused the request and nothing was recorded, so the caller can
retry. `chain.sh` solves the requests in order inside one session and writes `<out_root>/<NN>_<task_id>/` for each.

The experience file is injected verbatim as the prompt's experience section; the duties file is appended after the
deliverable (how the protocols ask the agent to keep notes or build tools). The runner copies the task's `inbox/` into
the working directory. Inside the sandbox the agent sees the data space at `/data/<space>`, its working directory, and
nothing else of this repository.

| harness | what it is | environment |
|---|---|---|
| `codex` | Codex CLI 0.155.1, `codex exec` with reasoning effort high | `MODEL`, `CODEX_PROFILE` (a profile in `~/.codex/config.toml` with the provider and base URL), `ALLOWED_HOSTS` |
| `pi` | Pi coding agent 0.86.0, thinking high | `MODEL`, `MODEL_API_KEY`, `PI_PROVIDER` (defined in `~/.pi/agent/models.json`), `PI_BIN`, `ALLOWED_HOSTS` |
| `hermes` | Hermes Agent 0.14.0, `hermes-cli` toolset, no rules files, no memory or skills of its own | `MODEL`, `HERMES_PROVIDER`, `HERMES_APP`, `HERMES_KEY_ENV`, `MODEL_API_KEY`, `ALLOWED_HOSTS` |
| `deepagent` | LangChain DeepAgents 0.7.17 with a local shell backend | `MODEL`, `MODEL_BASE_URL`, `MODEL_API_KEY`, `DEEPAGENT_PYTHON`, `ALLOWED_HOSTS` |
| `spider` | Spider-Agent-Lite of Spider 2.0 (commit cafb8673): its own prompt, action space and parser, with the Docker container replaced by the sandbox; the parser accepts one text format per action and ends a run after four responses it cannot parse | `MODEL`, `MODEL_BASE_URL`, `MODEL_API_KEY`, `SPIDER_AGENT_HOME` (the `methods/spider-agent-lite` directory), `SPIDER_PYTHON`, `ALLOWED_HOSTS` |
| `react` | ReAct-based data agent: one chat-completions loop with sql, read_file, run_python, write_file | `MODEL`, `MODEL_BASE_URL`, `MODEL_API_KEY`, `ALLOWED_HOSTS` |

## Limits

All limits are set in `limits.sh`.

| harness | time per query | steps | reasoning / sampling | attempts on gateway failure | per-command limit |
|---|---|---|---|---|---|
| codex | 40 min | no cap | reasoning effort high | 12, resuming the session | none |
| pi | 40 min | no cap | thinking high | 6, resuming the session | none |
| hermes | 40 min | no cap | reasoning effort high | 3, resuming the session | none |
| deepagent | 40 min | 60 tool calls (graph recursion limit 140) | temperature 0 | 3 | shell 300 s |
| spider | 40 min | 60 steps | Spider-Agent defaults: temperature 0.5, top-p 0.9, 2,500 output tokens, 25-turn history | 3 | command 180 s |
| react | 40 min | 60 tool calls | temperature 0 | 3 | Python 120 s; SQL returns 60 rows; file reads 12,000 characters |

Each query has one 40-minute limit shared by all its attempts. A request the model gateway refuses is retried in the
same session; a run that ends without an answer file for any other reason, or reaches the limit, is graded as a failure.
Inside the sandbox every DuckDB connection uses 4 threads.

Other settings: `PYTHON_BIN` (the interpreter with duckdb and pandas that the agent uses inside the sandbox), `DATA_ROOT`.

Token accounting comes from each harness's own session records (Codex rollouts, Pi session files, the usage files of
the ReAct, DeepAgents and Spider-Agent loops, Hermes' state database) through `fdabench2/costs.py`; chains that share one session are split per request at the
message that starts each request.
