#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
parse_args "$@"
render_prompt "$SOLVE/prompt.md"
LOOP="$ROOT/harnesses/react/loop.py"
start_clock; RC=1
for A in $(seq "$LOOP_ATTEMPTS"); do
  timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$SOLVE" --ro "$LOOP" --env "MODEL_API_KEY=$MODEL_API_KEY" -- \
    python3 "$LOOP" --workspace "/data/$SPACE" --db "/data/$SPACE/output/duckdb/$SPACE.duckdb" --prompt "$SOLVE/prompt.md" --model "$MODEL" --base-url "$MODEL_BASE_URL" --max-tools "$MAX_TOOLS" > "$SOLVE/react.out" 2> "$SOLVE/react.err" < /dev/null; RC=$?
  answered && break
  [ "$RC" = 75 ] || break
  expired && { RC=1; break; }
done
if ! answered && [ "$RC" = 75 ]; then echo "$TASK: gateway failure, nothing recorded" >&2; exit 75; fi
finish react "react_exit=$RC" "attempts=$A"
