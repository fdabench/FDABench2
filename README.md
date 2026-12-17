<div align="center">
  <img src="assets/ntu_logo.png" height="40" alt="Nanyang Technological University" />
  <h1>FDABench2</h1>
  <h3>From Solving Data Tasks to Learning a Data Space:<br>Benchmarking Learning Capabilities of Data Agents</h3>
  <p>
    &nbsp;&nbsp;🏆 <a href="https://fdabench.github.io/FDABench2/">Leaderboard</a>&nbsp;&nbsp;|&nbsp;&nbsp;
    📑 <a href="https://arxiv.org/abs/2612.16865">Paper</a>&nbsp;&nbsp;|&nbsp;&nbsp;
    🤗 <a href="https://huggingface.co/datasets/DataInternSubmission/DataIntern-DataSpaces">Data Spaces</a>&nbsp;&nbsp;|&nbsp;&nbsp;
    🔗 <a href="https://github.com/fdabench/FDAbench">FDABench (KDD'26)</a>&nbsp;&nbsp;
  </p>
</div>

<p align="center">
Ziting Wang<sup>1</sup>, Mengying Xu<sup>1</sup>, Zheng Wang<sup>1</sup>, Yunyang Liu<sup>2</sup>, Zuhao Yang<sup>1</sup>, Yanyu Chen<sup>3</sup>, Rui Lin<sup>2</sup>, Xinghan Ren<sup>1</sup>, Yichu Chen<sup>1</sup>, Chengyi Zhang<sup>1</sup>, Zhongyi Liu<sup>2</sup>, Zili Wang<sup>3</sup>, Keming Wu<sup>3</sup>, Chuanjie Gong<sup>1</sup>, Xiaoying Tan<sup>2</sup>, Luning Wang<sup>3</sup>, Cong Wang<sup>2</sup>, Ran Bai<sup>2</sup>, Zhenghai Zhang<sup>2</sup>, Wei Liu<sup>2</sup>, Yang Ren<sup>2</sup>, Xun Xue<sup>2</sup>, Gao Cong<sup>1</sup>
</p>

<p align="center">
<sup>1</sup>Nanyang Technological University &nbsp; <sup>2</sup>Huawei 2012 Labs DataGallery Team &nbsp; <sup>3</sup>Independent Researcher
</p>

## 📢 News

- 🎉 FDABench2 is accepted by ICLR 2027.

## 📖 Overview

FDABench2 is a benchmark for evaluating the learning capabilities of data agents over enterprise data spaces. A data
agent receives a workload of queries over one data space (databases, data files and documents) and carries experience
from one query to the next. Three scenarios are measured:

- **Procedural reuse**: a later query repeats a procedure the data agent has already carried out.
- **Data space understanding**: a query needs data space knowledge that an earlier query revealed.
- **Data space changes**: a condition of the data space changes, such as a new policy, and the data agent must apply
  the new knowledge while keeping the old knowledge where it still holds.

<p align="center"><img src="assets/scenarios.png" alt="The three learning scenarios" width="95%"/></p>

The release has 742 queries over 15 data spaces, organized into 84 workloads with 37 reuse chains, 6 long reuse
sequences, 64 understanding tests and 19 data space change tests. The Lite tier has 193 queries in 49 tests (9 chains,
5 long sequences, 27 understanding tests, 8 data space change tests). `workloads/manifest.json` gives the scenario of
each query.

142 Lite queries form a hidden test set: their questions are released, their reference programs, grading
items and rubrics are not. Scores on the full Lite tier come from the [leaderboard](https://fdabench.github.io/FDABench2/):
`scripts/quickstart.sh submit` packs every run, and the maintainers grade the hidden queries (see
[leaderboard/README.md](leaderboard/README.md)). Every other query is released with its reference program, grading
items and rubric.

<p align="center"><img src="assets/overview.png" alt="Construction and evaluation of FDABench2" width="95%"/></p>

Main findings across 13 LLMs, 6 agent harnesses and 4 memory mechanisms:

- Reusing procedures cuts tool calls by 81% and cost by 60% on FDABench2-Full.
- Compared with unrelated experience from the same data space, experience that contains the needed data space
  knowledge raises accuracy by 15–28 points for twelve of thirteen models on FDABench2-Lite.
- Data space changes remain hard: few data agents answer correctly both before and after a change, and most failures
  come from applying knowledge where it no longer holds.

## 🏆 Leaderboard

The [leaderboard](https://fdabench.github.io/FDABench2/) ranks data agents on FDABench2-Lite by accuracy with experience,
cost per solved query, and the metrics of each scenario. It starts with the runs of the paper (13 models with the Codex
harness and structured memory). To add an entry, run the Lite tier and open a pull request; see
[leaderboard/README.md](leaderboard/README.md).

## ⚡ Quick start

```bash
export MODEL=openai/gpt-5.6-sol MODEL_BASE_URL=https://openrouter.ai/api/v1 MODEL_API_KEY=...
scripts/quickstart.sh setup        # Python requirements and the Hugging Face CLI
scripts/quickstart.sh data lite    # data spaces of the Lite tier from Hugging Face (data full for all 15)
scripts/quickstart.sh check        # packages, sandbox, data and model gateway
scripts/quickstart.sh smoke        # one query end to end
scripts/quickstart.sh lite         # every Lite protocol, resumable; then results/numbers.json
```

`HARNESS` selects the harness (default `react`, which needs nothing beyond Python). To evaluate your own data agent,
set `HARNESS=custom` and the command that starts it; see [harnesses/custom/README.md](harnesses/custom/README.md).
With a coding agent, open the repository and ask it to evaluate a model: the `fdabench2-eval` skill runs these steps.

## 🛠️ Setup

```
pip install -r requirements.txt
sudo apt install bubblewrap
scripts/get_data.sh
export DATA_ROOT=$PWD/data_spaces
```

The data spaces (68 GB) are on Hugging Face: [FDABench2 data spaces](https://huggingface.co/datasets/DataInternSubmission/DataIntern-DataSpaces).
Harnesses read the model from `MODEL`, `MODEL_BASE_URL` and `MODEL_API_KEY`.

## ⚙️ Usage

```
harnesses/react/solve.sh us_retail_banking_supervision.04 runs/try
```

The runner renders the prompt, runs the agent in the sandbox, grades the answer and prices the session. `det_pass` in
the record is true when every deterministic check passes.

### Memory mechanisms

The protocols take `--memory`: `M0` (no experience), `M1` (session logs: the final report of each earlier session),
`M1L` (session logs, full log: every command and its output, head and tail of each session, 120,000 characters in
total), `M3` (structured memory: notes and programs written by the data agent), `mem0` and `zep`. `M1L` reuses the
earlier sessions of a finished `M1` run of the same test when there is one.

### Reference programs

```
python -m fdabench2.reference us_retail_banking_supervision.04           # print the reference answer
python -m fdabench2.reference us_retail_banking_supervision.04 --check   # compare it with grading.json
```

Reference programs read the data spaces under `DATA_ROOT` and run from the data space folder. Some of them call
`pdftotext` (`sudo apt install poppler-utils`). 604 of the 605 released reference programs reproduce their reference
answer on the released data; `steam_public_user_behavior_foundation.g11f_stm_r2s_02_src` needs the Steam hardware
survey page, which the data spaces do not redistribute (its source URL is in the Hugging Face `licence_screen/`).

## 📂 Repository

```
FDABench2/
├── tasks/<space>/<task_id>/      one folder per query
│   ├── task.json                 the question and the answer contract shown to the agent
│   ├── grading.json              deterministic checks and known-wrong answers
│   ├── rubric.json               process and result items (not used for scoring)
│   ├── revision.json             content hashes; every run record carries the task revision
│   ├── inbox/                    attachments given with the question
│   └── reference/                reference program and wrong-answer fingerprints
├── tasks/<space>/_shared/        code shared by the reference programs of a data space; tasks/_shared/sources.py
├── workloads/
│   ├── chains.json               reuse chains: three queries sharing one procedure
│   ├── understanding_events.json source query, knowledge, targets, matched unrelated queries
│   ├── revision_events.json      data space changes: old and new rule, queries before and after the change
│   ├── long_sequences.json       nine or ten requests of one routine, the last ones held out
│   ├── lite.json                 the Lite tier
│   ├── manifest.json             the queries, their scenarios and the hidden test set
│   └── prices.json               list prices used for cost
├── data_spaces/<space>/          schema docs, pipelines, modeling.yaml, sources.yaml; the data is linked in as output/
├── feedback/                     an example of the anonymized enterprise feedback behind the data spaces
├── fdabench2/                   the library
│   ├── prompt.py                 the solver prompt, identical for every harness
│   ├── grader.py, grade.py       deterministic grading
│   ├── experience.py             how session logs (final reports or full logs) and structured memory enter the prompt
│   ├── memory/                   Mem0 and Zep adapters
│   ├── costs.py, trace.py        tokens, USD, tool calls from each harness's session records
│   ├── results.py                run records -> metrics of the paper
│   ├── reference.py              runs the reference program of a released query
│   ├── submit.py, rescore.py     packs the runs of a label; grades them again
│   ├── leaderboard.py            validates, scores and publishes leaderboard submissions
│   ├── stats.py                  paired tests (hierarchical bootstrap, Holm)
│   └── audit.py                  model audit and long-sequence program audit
├── harnesses/                    codex, pi, hermes, deepagent, spider, react: solve.sh (one query), chain.sh (one session)
│   ├── custom/                   bring your own data agent (AGENT_CMD)
│   └── sandbox.sh                bubblewrap sandbox: data read-only, no network except the model gateway
├── protocols/                    chain.py, understanding.py, revision.py, long_sequence.py, remove_k.py, run_lite.sh, run_full.sh
├── analysis/                     tables.py, figures.py, error_taxonomy.py, k_presence.py
├── scripts/quickstart.sh         one entry point: check, setup, data, smoke, lite, full, results, submit
├── scripts/get_data.sh           downloads the data spaces from Hugging Face and links them in
├── leaderboard/submissions/      one folder per leaderboard entry: submission.json, runs.zip, scores.json
├── assets/                       figures and logos of this README
├── docs/                         the leaderboard site (GitHub Pages), built by python -m fdabench2.leaderboard build
├── semantic_tests/               semantic tests of data agents' understanding of business rules (future work)
└── .claude/skills/fdabench2-eval a skill that walks a coding agent through the evaluation (also at .agents/skills/)
```

## 🧪 Semantic tests

`semantic_tests/` holds semantic tests for evaluating how well data agents understand the business rules of a data
space. They are separate from the benchmark and will be extended in future work; see
[semantic_tests/README.md](semantic_tests/README.md).

## 📝 Citation

If you find FDABench2 useful, please cite:

```bibtex
@inproceedings{wang2027fdabench2,
  title     = {From Solving Data Tasks to Learning a Data Space: Benchmarking Learning Capabilities of Data Agents},
  author    = {Wang, Ziting and Xu, Mengying and Wang, Zheng and Liu, Yunyang and Yang, Zuhao and Chen, Yanyu and Lin, Rui and Ren, Xinghan and Chen, Yichu and Zhang, Chengyi and Liu, Zhongyi and Wang, Zili and Wu, Keming and Gong, Chuanjie and Tan, Xiaoying and Wang, Luning and Wang, Cong and Bai, Ran and Zhang, Zhenghai and Liu, Wei and Ren, Yang and Xue, Xun and Cong, Gao},
  booktitle = {International Conference on Learning Representations (ICLR)},
  year      = {2027}
}
```

The first FDABench ([fdabench/FDAbench](https://github.com/fdabench/FDAbench), KDD'26):

```bibtex
@inproceedings{wang2026fdabench,
  title     = {FDABench: A Benchmark for Data Agents on Analytical Queries over Heterogeneous Data},
  author    = {Wang, Ziting and Zhang, Shize and Yuan, Haitao and Zhu, Jinwei and Dong, Wei and Cong, Gao},
  booktitle = {Proceedings of the 32nd ACM SIGKDD Conference on Knowledge Discovery and Data Mining (KDD)},
  year      = {2026}
}
```

## 📄 License

The code is released under the [MIT License](LICENSE). The data spaces are built from public sources, which each
data space lists in `sources.yaml` and the Hugging Face catalog lists per document; files whose terms do not allow
redistribution are not included and are listed with their source and terms URLs in the Hugging Face `licence_screen/`.
