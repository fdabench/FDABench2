# FDABench2 leaderboard

The leaderboard at https://fdabench.github.io/FDABench2/ is built from the folders in `submissions/`. A submission is a
pull request that adds one folder. The maintainers grade it, including the 142 hidden test queries, and the site shows
only the scores they compute.

## Submit

1. Run the Lite tier with your model and harness. A custom data agent uses `HARNESS=custom`
   (`harnesses/custom/README.md`).

   ```bash
   scripts/quickstart.sh lite
   scripts/quickstart.sh results      # your own numbers for the released queries
   scripts/quickstart.sh submit       # <label>_submission.zip with every run
   ```

   `<label>` is `<model>__<harness>`, the folder under `runs/`. The archive holds the answers, run records, costs and
   agent logs of every run; the sandbox files and memory stores are left out.

2. Add a folder `submissions/<YYYY-MM-DD>_<team>_<model>__<harness>/` (lower case) with

   - `submission.json`, described below;
   - `runs.zip`, the archive from step 1. If it is over 50 MB, upload it elsewhere (a Hugging Face dataset, for
     example) and give the link in `runs_url` instead.

3. Check the folder and open a pull request titled `[Leaderboard] <team> - <model> (<harness>)`:

   ```bash
   python -m fdabench2.leaderboard validate <folder name>
   ```

### submission.json

| field | required | meaning |
|---|---|---|
| `model` | yes | model name as shown on the leaderboard, e.g. `GPT-5.6-Sol` |
| `harness` | yes | `react`, `codex`, `pi`, `hermes`, `deepagent`, `spider` or `custom` |
| `memory` | yes | memory mechanism, e.g. `structured memory`, `session logs`, `Mem0`, or the name of your own |
| `team` | yes | team or organization |
| `date` | yes | date of the runs, `YYYY-MM-DD` |
| `tier` | yes | `lite` |
| `label` | yes | the run label, the top folder in `runs.zip` |
| `changes` | yes | every change to the released prompt, sandbox, limits or tools, or `none` |
| `model_id` | no | the model id sent to the endpoint |
| `agent`, `agent_url` | no | name and link of the data agent |
| `team_url`, `contact` | no | team page, contact address |
| `open_source` | no | `true` if the agent code is public |
| `runs_url` | no | download link of the archive, instead of `runs.zip` |
| `notes` | no | anything else the maintainers should know |

```json
{
 "model": "GPT-5.6-Sol",
 "model_id": "openai/gpt-5.6-sol",
 "harness": "custom",
 "agent": "MyDataAgent 1.2",
 "agent_url": "https://github.com/me/my-data-agent",
 "memory": "structured memory",
 "team": "My Lab",
 "date": "2026-12-01",
 "tier": "lite",
 "label": "gpt-5.6-sol__custom",
 "changes": "none",
 "open_source": true
}
```

## Rules

- Keep the released prompt, sandbox, 40-minute limit and grader, or describe every change in `changes`.
- The data agent may read only the data space and the request. Runs that read the reference programs, grading items
  or rubrics, other runs, or the network beyond the model endpoint are rejected.
- The logs must show the model named in `model_id`; runs served by another model are not counted.
- One entry per model, harness and memory mechanism. A newer submission with the same three replaces the older one.

## Scoring (maintainers)

The maintainers keep the reference programs and grading items of the hidden test queries in a private copy of
`tasks/`. With `FDABENCH2_PRIVATE` pointing to it, every run of the archive is graded again and the Lite metrics are
computed as in the paper:

```bash
FDABENCH2_PRIVATE=/path/to/private/tasks python -m fdabench2.leaderboard score <folder name>
```

`score` writes `scores.json` into the folder. The maintainers also read the agent logs before they merge. Every push to
`main` rebuilds `docs/data/` (`python -m fdabench2.leaderboard build`) and publishes `docs/` to GitHub Pages
(`.github/workflows/pages.yml`).

The entries with `"source": "paper"` are the runs of the FDABench2 paper (Codex, structured memory), with the scores
of its main table.
