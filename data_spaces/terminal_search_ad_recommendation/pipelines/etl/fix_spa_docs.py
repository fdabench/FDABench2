
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

import requests

from _common import SCENARIO_DIR, USER_AGENT, docs_dir, ensure_dir

SPA_TARGETS: list[tuple[str, str, str, str]] = [
    ("avazu_ctr", "kaggle_competition_overview",
     "https://www.kaggle.com/c/avazu-ctr-prediction/overview", "html"),
    ("avazu_ctr", "kaggle_data_description",
     "https://www.kaggle.com/c/avazu-ctr-prediction/data", "html"),
]


def _sha16(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def _wayback_snapshot_url(url: str) -> str | None:
    api = f"https://archive.org/wayback/available?url={url}"
    try:
        r = requests.get(api, timeout=30,
                         headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        snap = r.json().get("archived_snapshots", {}).get("closest", {})
        if snap.get("available"):
            wb_url = snap.get("url", "")
            if "/web/" in wb_url and "id_/" not in wb_url:
                wb_url = wb_url.replace("/web/", "/web/", 1).replace(
                    "/http", "id_/http").replace("/https", "id_/https")
            return wb_url
    except Exception:
        pass
    return None


def main() -> int:
    results = []
    for source_id, slice_key, url, kind in SPA_TARGETS:
        out_dir = docs_dir(source_id)
        fname = f"{slice_key}.{kind}"
        path = out_dir / fname

        wb = _wayback_snapshot_url(url)
        if not wb:
            results.append({
                "source_id": source_id, "slice_key": slice_key,
                "status": "no_wayback", "url": url,
            })
            continue
        print(f"  [wb] {source_id}/{slice_key} <- {wb}", flush=True)

        try:
            resp = requests.get(wb, timeout=60,
                                headers={"User-Agent": USER_AGENT,
                                         "Accept": "*/*"},
                                allow_redirects=True)
            resp.raise_for_status()
        except Exception as exc:
            results.append({
                "source_id": source_id, "slice_key": slice_key,
                "status": "wayback_failed", "url": wb,
                "reason": str(exc),
            })
            time.sleep(1.0)
            continue

        blob = resp.content
        if len(blob) < 8000:
            results.append({
                "source_id": source_id, "slice_key": slice_key,
                "status": "wayback_too_small", "url": wb,
                "bytes": len(blob),
            })
            time.sleep(1.0)
            continue

        ensure_dir(path.parent)
        path.write_bytes(blob)
        rec = {
            "source_id": source_id,
            "slice_key": slice_key,
            "status": "wayback",
            "url": wb,
            "primary_url": url,
            "path": str(path.relative_to(SCENARIO_DIR)),
            "kind": kind,
            "bytes": len(blob),
            "sha16": _sha16(blob),
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        results.append(rec)

        manifest_path = out_dir / "_manifest.jsonl"
        rows: dict[str, dict] = {}
        if manifest_path.exists():
            for line in manifest_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        r = json.loads(line)
                        rows[r.get("slice_key", "")] = r
                    except json.JSONDecodeError:
                        continue
        rows[slice_key] = rec
        with open(manifest_path, "w", encoding="utf-8") as fh:
            for k in sorted(rows.keys()):
                fh.write(json.dumps(rows[k], ensure_ascii=False) + "\n")

        time.sleep(1.0)

    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
