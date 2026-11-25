---
name: fdabench2-eval
description: Set up FDABench2 and evaluate a model or your own data agent on it end to end - check the environment, download the data spaces from Hugging Face, run one query as a smoke test, run the Lite or Full tier, read the metrics, and pack the hidden-test answers. Use when the user wants to run, reproduce, or plug an agent into FDABench2 (also "评测", "跑 benchmark", "接入我的 agent").
---

# Evaluate on FDABench2

Everything goes through one script, `scripts/quickstart.sh`, run from the repository root. Each step is safe to rerun:
finished downloads and finished runs are skipped.

## 1. Collect the settings

Ask the user only for what is missing:

| setting | meaning | example |
|---|---|---|
| `MODEL` | model id sent to the endpoint | `openai/gpt-5.6-sol` |
| `MODEL_BASE_URL` | OpenAI-compatible endpoint | `https://openrouter.ai/api/v1` |
| `MODEL_API_KEY` | key for the endpoint | read from the user's environment |
| `HARNESS` | `react` (default, no install), `codex`, `pi`, `hermes`, `deepagent`, `spider`, or `custom` for their own agent | `react` |
| tier | `lite` (49 tests, 193 queries) or `full` (84 workloads, 742 queries) | `lite` |

Never print, echo or log `MODEL_API_KEY`. If the user pastes a key, export it in the command without repeating it in
your reply.

## 2. Run the steps in order

```bash
scripts/quickstart.sh setup          # pip requirements and the Hugging Face CLI; bubblewrap needs: sudo apt install bubblewrap
scripts/quickstart.sh data lite      # data spaces of the tier (or: data full, data <space> ...); the full set is 68 GB
scripts/quickstart.sh check          # every line should say ok; fix what it reports before going on
scripts/quickstart.sh smoke          # one query end to end (a few minutes); prints det_pass, tool calls, tokens, USD
scripts/quickstart.sh lite           # or: full; long-running, so start it in the background and report progress
scripts/quickstart.sh results        # results/numbers.json
scripts/quickstart.sh submit         # zip of every run, for the leaderboard (the maintainers grade the 142 hidden queries)
```

- Run `check` again after any fix. Typical fixes: install a package it names; on Ubuntu 24.04 bubblewrap needs
  `sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`; the model line fails when the endpoint, model id
  or key is wrong.
- The commands that need `sudo` are for the user to run; suggest them, do not run them yourself.
- A tier run takes hours. Start it in the background, tell the user where the runs are (`runs/<model>__<harness>/`),
  and resume the same command after an interruption.
- `PARALLEL` (default 4) sets how many queries run at once; raise it only if the endpoint's rate limit allows.
- The Full tier also runs Mem0 and Zep: `pip install mem0ai graphiti-core[kuzu]` first.

## 3. Plug in the user's own data agent

Use `HARNESS=custom`. The agent gets the same prompt, sandbox, 40-minute limit and grader as the built-in harnesses.
Read `harnesses/custom/README.md`, then set:

- `AGENT_HOME`: the directory with the agent's code and its environment (mounted read-only in the sandbox);
- `AGENT_CMD`: the command that solves one request. It reads `$PROMPT_FILE` and writes
  `$SOLVE_DIR/submission/answer.json`. The data space is at `$WORKSPACE`, its DuckDB file at `$DB`;
- `AGENT_ENV` (optional): names of extra environment variables to pass in.

For reuse chains the agent should keep its conversation or memory in `$SESSION_DIR`, which stays the same across the
requests of one chain. To report cost, the agent writes token usage to `$USAGE_FILE` (format in the README).

Help the user write `AGENT_CMD`, then run `smoke` until `det_pass` is printed and the answer file has the fields the
prompt asks for. Only then start a tier.

## 4. Report

After `smoke`, give the record line and the solve directory. After a tier, read `results/numbers.json` and report,
per scenario, accuracy and cost: reuse (tool calls and cost by position in the chain), understanding (accuracy with
no, unrelated and relevant experience, and the learning gain), and data space changes (accuracy before and after the
change). Point to `analysis/tables.py` for the tables of the paper.

To put the result on the leaderboard, follow `leaderboard/README.md`: add `leaderboard/submissions/<date>_<team>_<model>__<harness>/`
with `submission.json` and the archive from `submit`, run `python -m fdabench2.leaderboard validate`, and help the user
open the pull request. Do not open it without the user's confirmation.
