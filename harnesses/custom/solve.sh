#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
[ -n "${AGENT_CMD:-}" ] || { echo "custom harness: set AGENT_CMD (see harnesses/custom/README.md)" >&2; exit 2; }
parse_args "$@"
render_prompt "$SOLVE/prompt.md"
source "$ROOT/harnesses/custom/env.sh"
start_clock; RC=1
for A in $(seq "$LOOP_ATTEMPTS"); do
  timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$SOLVE" "${AGENT_RO[@]}" "${AGENT_ENVS[@]}" \
    --env "PROMPT_FILE=$SOLVE/prompt.md" --env "SOLVE_DIR=$SOLVE" --env "SESSION_DIR=$SOLVE" --env "USAGE_FILE=$SOLVE/agent_usage.json" -- \
    bash -c "$AGENT_CMD" > "$SOLVE/agent.out" 2> "$SOLVE/agent.err" < /dev/null; RC=$?
  answered && break
  [ "$RC" = 75 ] || break
  expired && { RC=1; break; }
done
if ! answered && [ "$RC" = 75 ]; then echo "$TASK: gateway failure, nothing recorded" >&2; exit 75; fi
finish custom "agent_exit=$RC" "attempts=$A"
