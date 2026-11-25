#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$ROOT/hf_data}"
REPO="DataInternSubmission/DataIntern-DataSpaces"
if [ ! -d "$DEST/spaces" ]; then
  hf download "$REPO" --repo-type dataset --local-dir "$DEST" ${SPACES:+--include "spaces/$SPACES/*"}
fi
for d in "$ROOT"/data_spaces/*/; do
  s=$(basename "$d")
  [ -d "$DEST/spaces/$s" ] || continue
  ln -sfn "$DEST/spaces/$s" "$d/output"
  for x in datasets documents duckdb; do ln -sfn "output/$x" "$d/$x"; done
done
echo "data spaces linked under $ROOT/data_spaces; export DATA_ROOT=$ROOT/data_spaces or link /data to it"
