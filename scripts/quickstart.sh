#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
export FDABENCH2_ROOT="$ROOT" DATA_ROOT="${DATA_ROOT:-$ROOT/data_spaces}"
HARNESS="${HARNESS:-react}"; PARALLEL="${PARALLEL:-4}"; PY="${PYTHON_BIN:-python3}"
HF_REPO="DataInternSubmission/DataIntern-DataSpaces"; HF_DIR="${HF_DIR:-$ROOT/hf_data}"
SMOKE_TASK_DEFAULT="us_retail_banking_supervision.04"

usage() {
  cat <<'TXT'
Usage: scripts/quickstart.sh <command>
  check              check Python packages, sandbox, data and model gateway
  setup              install the Python requirements and the Hugging Face CLI
  data [lite|full|<space> ...]   download data spaces and link them in (default: lite)
  smoke [task_id]    solve one query end to end and print its record
  lite | full        run every protocol of a tier (resumable), then compute the metrics
  results            ingest the runs and write results/numbers.json
  submit             pack every run of the label for the leaderboard (leaderboard/README.md)
Settings: MODEL, MODEL_BASE_URL, MODEL_API_KEY (the model), HARNESS (default react), PARALLEL (default 4).
TXT
}

ok() { printf '  \033[32mok\033[0m    %s\n' "$*"; }
bad() { printf '  \033[31mmissing\033[0m %s\n' "$*"; FAIL=1; }
warn() { printf '  \033[33mnote\033[0m  %s\n' "$*"; }
die() { echo "quickstart: $*" >&2; exit 1; }

spaces_for() {
  "$PY" - "$1" <<'PY'
import json, sys
tier = sys.argv[1]
W = lambda f: json.load(open(f"workloads/{f}.json"))
keys = {"chains": "chain_id", "long_sequences": "sequence_id", "understanding_events": "event_id", "revision_events": "event_id"}
lite = W("lite")
out = set()
for f, k in keys.items():
    for e in W(f):
        if tier == "full" or e[k] in set(lite[f]):
            out.add(e["space"])
print(" ".join(sorted(out)))
PY
}

linked() { [ -d "$DATA_ROOT/$1/output/duckdb" ]; }

model_env() {
  [ -n "${MODEL:-}" ] || die "set MODEL, e.g. export MODEL=openai/gpt-5.6-sol"
  [ -n "${MODEL_BASE_URL:-}" ] || die "set MODEL_BASE_URL, an OpenAI-compatible endpoint, e.g. https://openrouter.ai/api/v1"
  export MODEL_API_KEY="${MODEL_API_KEY:-}"
  local host; host="$("$PY" -c 'import sys,urllib.parse;print(urllib.parse.urlparse(sys.argv[1]).hostname or "")' "$MODEL_BASE_URL")"
  case " ${ALLOWED_HOSTS:-} " in *" $host "*) ;; *) export ALLOWED_HOSTS="${ALLOWED_HOSTS:-} $host";; esac
}

ping_model() {
  "$PY" - <<'PY'
import json, os, sys, urllib.request
body = json.dumps({"model": os.environ["MODEL"], "messages": [{"role": "user", "content": "Reply with the word ok."}], "max_tokens": 16}).encode()
req = urllib.request.Request(os.environ["MODEL_BASE_URL"].rstrip("/") + "/chat/completions", body,
                             {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("MODEL_API_KEY", "")})
try:
    r = json.load(urllib.request.urlopen(req, timeout=120))
    print((r["choices"][0]["message"].get("content") or "").strip()[:40] or "(empty reply)")
except Exception as e:
    print(f"error: {str(e)[:200]}"); sys.exit(1)
PY
}

harness_check() {
  case "$HARNESS" in
    react) ok "harness react (built in)";;
    codex) command -v codex >/dev/null && ok "harness codex: $(codex --version 2>/dev/null | head -1)" || bad "codex CLI (npm i -g @openai/codex@0.155.1), and CODEX_PROFILE";;
    pi) command -v "${PI_BIN:-pi}" >/dev/null && ok "harness pi" || bad "pi coding agent (PI_BIN), and PI_PROVIDER";;
    hermes) command -v hermes >/dev/null && ok "harness hermes" || bad "hermes agent, and HERMES_PROVIDER";;
    deepagent) [ -n "${DEEPAGENT_PYTHON:-}" ] && ok "harness deepagent ($DEEPAGENT_PYTHON)" || bad "DEEPAGENT_PYTHON (an environment with deepagents==0.7.17)";;
    spider) [ -n "${SPIDER_AGENT_HOME:-}" ] && ok "harness spider ($SPIDER_AGENT_HOME)" || bad "SPIDER_AGENT_HOME and SPIDER_PYTHON";;
    custom) [ -n "${AGENT_CMD:-}" ] && ok "harness custom: AGENT_CMD is set" || bad "AGENT_CMD for the custom harness (harnesses/custom/README.md)";;
    *) bad "unknown HARNESS=$HARNESS (react, codex, pi, hermes, deepagent, spider, custom)";;
  esac
}

cmd_check() {
  FAIL=0
  echo "Python and packages"
  "$PY" -c 'import sys; assert sys.version_info >= (3, 10)' 2>/dev/null && ok "$("$PY" --version)" || bad "Python 3.10 or newer (PYTHON_BIN)"
  for m in duckdb pandas pyarrow yaml openpyxl pdfplumber; do "$PY" -c "import $m" 2>/dev/null && ok "$m" || bad "$m (scripts/quickstart.sh setup)"; done
  for m in bs4 lxml pypdf xlrd; do "$PY" -c "import $m" 2>/dev/null && ok "$m" || warn "$m is needed to run reference programs (scripts/quickstart.sh setup)"; done
  command -v pdftotext >/dev/null && ok "pdftotext" || warn "pdftotext is needed to run some reference programs (sudo apt install poppler-utils)"
  echo "Sandbox"
  if ! command -v bwrap >/dev/null; then bad "bubblewrap (sudo apt install bubblewrap)"
  elif bwrap --ro-bind / / --dev /dev --proc /proc true 2>/dev/null; then ok "bubblewrap $(bwrap --version | awk '{print $2}')"
  else bad "bubblewrap cannot create a namespace; on Ubuntu 24.04 run: sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0"; fi
  echo "Data spaces ($DATA_ROOT)"
  command -v hf >/dev/null && ok "Hugging Face CLI" || bad "Hugging Face CLI (pip install -U 'huggingface_hub[cli]')"
  local n=0 need missing=()
  for s in $(spaces_for full); do linked "$s" && n=$((n+1)) || missing+=("$s"); done
  [ "$n" -gt 0 ] && ok "$n of 15 data spaces linked" || bad "no data space linked (scripts/quickstart.sh data)"
  need=$(spaces_for lite); local lm=0; for s in $need; do linked "$s" || lm=$((lm+1)); done
  [ "$lm" = 0 ] && ok "all data spaces of the Lite tier" || warn "$lm data spaces of the Lite tier are not linked yet"
  echo "Model and harness"
  if [ -n "${MODEL:-}" ] && [ -n "${MODEL_BASE_URL:-}" ]; then
    model_env; local r; if r=$(ping_model); then ok "$MODEL at $MODEL_BASE_URL replies: $r"; else bad "$MODEL at $MODEL_BASE_URL: $r"; fi
  else bad "MODEL and MODEL_BASE_URL (and MODEL_API_KEY) are not set"; fi
  harness_check
  [ "$FAIL" = 0 ] && echo "Ready. Next: scripts/quickstart.sh smoke" || { echo "Fix the missing items above."; return 1; }
}

cmd_setup() {
  "$PY" -m pip install -r requirements.txt "huggingface_hub[cli]>=0.30"
  command -v bwrap >/dev/null || echo "Install the sandbox as well: sudo apt install bubblewrap"
  command -v pdftotext >/dev/null || echo "Reference programs also use pdftotext: sudo apt install poppler-utils"
}

cmd_data() {
  command -v hf >/dev/null || die "the Hugging Face CLI is missing: scripts/quickstart.sh setup"
  local want=()
  [ $# -eq 0 ] && set -- lite
  for a in "$@"; do
    case "$a" in lite|full) want+=($(spaces_for "$a"));; *) [ -d "data_spaces/$a" ] || die "unknown data space $a"; want+=("$a");; esac
  done
  mkdir -p "$HF_DIR"
  for s in $(printf '%s\n' "${want[@]}" | sort -u); do
    echo "downloading $s"; hf download "$HF_REPO" --repo-type dataset --local-dir "$HF_DIR" --include "spaces/$s/*" > /dev/null
  done
  bash scripts/get_data.sh "$HF_DIR"
}

cmd_smoke() {
  model_env; harness_check >/dev/null || true
  local task="${1:-$SMOKE_TASK_DEFAULT}"; local space="${task%%.*}"
  linked "$space" || die "data space $space is not linked: scripts/quickstart.sh data $space"
  local out="${FDABENCH2_RUNS:-$ROOT/runs}/smoke/${MODEL##*/}__$HARNESS/$task"
  echo "solving $task with $HARNESS / $MODEL (up to ${SOLVE_TIMEOUT:-2400} s) -> $out"
  bash "harnesses/$HARNESS/solve.sh" "$task" "$out" | tail -1 | "$PY" -c '
import json, sys
r = json.loads(sys.stdin.read())
print("  ".join(f"{k}={r.get(k)}" for k in ("det_pass", "tool_calls", "tokens", "usd")))'
  echo "prompt, log, answer and record are in $out"
}

cmd_tier() {
  local tier="$1"; model_env
  local m=(); for s in $(spaces_for "$tier"); do linked "$s" || m+=("$s"); done
  [ ${#m[@]} -eq 0 ] || die "data spaces not linked: ${m[*]} (scripts/quickstart.sh data $tier)"
  if [ "$tier" = full ]; then "$PY" -c 'import mem0, graphiti_core' 2>/dev/null || die "the full tier also runs Mem0 and Zep: pip install mem0ai graphiti-core[kuzu]"; fi
  echo "running the $tier tier with $HARNESS / $MODEL, $PARALLEL in parallel; finished runs are skipped on restart"
  bash "protocols/run_$tier.sh" "$HARNESS" "$PARALLEL"
  echo "metrics: results/numbers.json"
}

cmd_results() { "$PY" -m fdabench2.results ingest && "$PY" -m fdabench2.results numbers; echo "metrics: results/numbers.json"; }

cmd_submit() { [ -n "${MODEL:-}" ] || die "set MODEL"; "$PY" -m fdabench2.submit "${MODEL##*/}__$HARNESS"; }

case "${1:-help}" in
  check) cmd_check;;
  setup) cmd_setup;;
  data) shift; cmd_data "$@";;
  smoke) shift; cmd_smoke "$@";;
  lite|full) cmd_tier "$1";;
  results) cmd_results;;
  submit) cmd_submit;;
  *) usage;;
esac
