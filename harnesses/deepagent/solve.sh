#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
parse_args "$@"
render_prompt "$SOLVE/prompt.md"
LOOP="$ROOT/harnesses/deepagent/loop.py"
start_clock; RC=1
for A in $(seq "$LOOP_ATTEMPTS"); do
  timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$SOLVE" --ro "$LOOP" --ro "$(dirname "$(dirname "$DEEPAGENT_PYTHON")")" --env "MODEL_API_KEY=$MODEL_API_KEY" -- \
    "$DEEPAGENT_PYTHON" "$LOOP" --workspace "/data/$SPACE" --db "/data/$SPACE/output/duckdb/$SPACE.duckdb" --prompt "$SOLVE/prompt.md" --model "$MODEL" --base-url "$MODEL_BASE_URL" --max-tools "$MAX_TOOLS" > "$SOLVE/deepagent.out" 2> "$SOLVE/deepagent.err" < /dev/null; RC=$?
  answered && break
  [ "$RC" = 75 ] || break
  expired && { RC=1; break; }
done
if ! answered && [ "$RC" = 75 ]; then echo "$TASK: gateway failure, nothing recorded" >&2; exit 75; fi
finish deepagent "deepagent_exit=$RC" "attempts=$A"
