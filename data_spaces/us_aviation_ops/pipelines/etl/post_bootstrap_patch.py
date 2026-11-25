from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources.yaml"
DATASETS = ROOT / "output" / "datasets"

FORCE_SKIPPED: dict[str, str] = {
    "ntsb_aviation_events":
        "NTSB CAROL public POST endpoint returns SPA HTML (no machine-readable JSON); "
        "Wayback has no programmatic snapshot; bulk avall.zip retired upstream.",
    "faa_nasr_airports":
        "nfdc.faa.gov 28DaySub direct URLs returned 503/404 across 14 cycles × 5 templates; "
        "Wayback had no machine-readable capture of the CSV bundle.",
    "bts_t100_segment":
        "TranStats Tables.asp form-post endpoint has no curl-friendly URL; ArcGIS REST "
        "mirrors of T_100_Segment_All_Carriers all returned 4xx/5xx during bootstrap window.",
}


def main() -> dict:
    doc = yaml.safe_load(SOURCES.read_text()) or {}
    sources = doc.get("sources", []) or []
    changed: list[str] = []

    for s in sources:
        sid = s.get("id")
        if not sid:
            continue

        if sid in FORCE_SKIPPED:
            reason = FORCE_SKIPPED[sid]
            if s.get("implementation_status") != "skipped":
                s["implementation_status"] = "skipped"
                changed.append(sid)
            notes = s.setdefault("notes", []) or []
            tagline = f"[skipped] {reason}"
            if not any(tagline in (str(n) or "") for n in notes):
                notes.append(tagline)
                changed.append(sid + ":notes")
            continue

        layer = s.get("layer")
        if not layer:
            continue
        manifest = DATASETS / layer / "_manifest.jsonl"
        latest_ts = None
        if manifest.exists():
            for line in manifest.read_text().splitlines():
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("source_id") != sid or r.get("status") != "ok":
                    continue
                ts = r.get("retrieved_at")
                if ts and (latest_ts is None or ts > latest_ts):
                    latest_ts = ts
        if latest_ts:
            scope = s.setdefault("time_scope", {})
            if scope.get("last_extracted") != latest_ts:
                scope["last_extracted"] = latest_ts
                changed.append(sid + ":last_extracted")

    SOURCES.write_text(yaml.safe_dump(doc, sort_keys=False))

    decisions = ROOT / "output" / "summary" / "decisions.jsonl"
    decisions.parent.mkdir(parents=True, exist_ok=True)
    with decisions.open("a") as fh:
        fh.write(json.dumps({
            "ts": datetime.now(timezone.utc).isoformat(),
            "phase": "post_bootstrap_patch",
            "source_id": None,
            "decision": "fixup",
            "reason": f"forced_skipped={list(FORCE_SKIPPED.keys())}; touched={changed}",
        }) + "\n")

    return {"changed": changed, "force_skipped": list(FORCE_SKIPPED.keys())}


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
