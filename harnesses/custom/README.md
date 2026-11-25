# Bring your own data agent

The `custom` harness runs any data agent under the same prompt, sandbox, time limit and grader as the built-in
harnesses. Set `HARNESS=custom` and describe how to start your agent:

| variable | meaning |
|---|---|
| `AGENT_CMD` | shell command that solves one request; it runs inside the sandbox, in the solve directory |
| `AGENT_HOME` | directory with the agent's code and environment, mounted read-only in the sandbox |
| `AGENT_ENV` | names of further environment variables to pass in, e.g. `"OPENAI_API_KEY MY_FLAG"` |

Inside the sandbox the command sees:

| variable | value |
|---|---|
| `PROMPT_FILE` | the request: question, answer contract and, if any, the experience section |
| `SOLVE_DIR` | the solve directory; the answer goes to `$SOLVE_DIR/submission/answer.json`, as the prompt states |
| `SESSION_DIR` | the same directory for every request of a reuse chain; keep conversation or memory here |
| `WORKSPACE`, `DB` | the data space (`/data/<space>`, read-only) and its DuckDB file |
| `MODEL`, `MODEL_BASE_URL`, `MODEL_API_KEY` | the model settings |
| `USAGE_FILE` | where to write token usage, if you want cost in the record |

The usage file is optional:

```json
{"model": "my-model", "tool_calls": 12,
 "calls": [{"input_tokens": 5200, "cached_input_tokens": 4096, "output_tokens": 310}]}
```

The standard output of the command, saved as `agent.out`, is the session log that the full-log setting (`M1L`)
shows to later requests.

Exit code 75 tells the runner that the model gateway refused the request; it retries in the same session. Any other
exit without an answer file is graded as a failure.

Example: the ReAct agent of this repository, started through the custom harness.

```bash
export HARNESS=custom AGENT_HOME=$PWD/harnesses/react
export AGENT_CMD='python3 $AGENT_HOME/loop.py --workspace $WORKSPACE --db $DB --prompt $PROMPT_FILE \
  --model $MODEL --base-url $MODEL_BASE_URL --session $SESSION_DIR/session.json --usage $USAGE_FILE'
scripts/quickstart.sh smoke
```

`AGENT_HOME` is passed into the sandbox as well, so `AGENT_CMD` can refer to it.
