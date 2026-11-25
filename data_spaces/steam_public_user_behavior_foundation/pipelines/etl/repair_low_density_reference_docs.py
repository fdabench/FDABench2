#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import html
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


SCENARIO_ID = "steam_public_user_behavior_foundation"
REL_PATH = "output/documents/reference_docs/cheapshark_api_docs.html"
SOURCE_URL = "https://apidocs.cheapshark.com/"


def scenario_root() -> Path:
    return Path(__file__).resolve().parents[1]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def visible_text_bytes(data: bytes) -> int:
    raw = re.sub(rb"<script[^>]*>.*?</script>", b"", data, flags=re.IGNORECASE | re.DOTALL)
    raw = re.sub(rb"<style[^>]*>.*?</style>", b"", raw, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(rb"<[^>]+>", b" ", raw)
    text = re.sub(rb"\s+", b" ", text).strip()
    return len(text)


def cheapshark_endpoints(conn: sqlite3.Connection) -> list[str]:
    urls = {
        row[0]
        for row in conn.execute(
            """
            SELECT source_url FROM fact_cheapshark_deal
            UNION
            SELECT source_url FROM dim_store
            """
        )
        if row[0]
    }
    return sorted(urls)


def build_wrapper(original: bytes, endpoints: list[str]) -> bytes:
    original_sha = sha256_bytes(original)
    original_text = original.decode("utf-8", errors="replace")
    endpoint_items = "\n".join(f"<li><code>{html.escape(url)}</code></li>" for url in endpoints)
    body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>CheapShark API Docs - readable provenance wrapper</title>
</head>
<body>
  <main>
    <h1>CheapShark API Docs - readable provenance wrapper</h1>
    <p>This local file preserves a public Postman/SPA documentation snapshot captured from <a href="{SOURCE_URL}">{SOURCE_URL}</a>. The fetched page was script-rendered and had very little visible body text, so this wrapper exposes provenance text for offline audit while preserving the original fetched HTML below as escaped text.</p>
    <p>Original fetched SHA-256: <code>{original_sha}</code>. Original fetched byte length: <code>{len(original)}</code>. The original page metadata states that CheapShark is a price comparison site for PC games on Steam and other stores, and that its public API lets developers use pricing data in their own apps or sites.</p>
    <p>The current scenario uses CheapShark only as a public price/deal proxy. It does not model private purchases or payment transactions. Structured evidence remains in <code>dim_store</code> and <code>fact_cheapshark_deal</code>; this document is methodology/provenance context.</p>
    <h2>Observed no-auth endpoints used by this scenario</h2>
    <ul>
      {endpoint_items}
    </ul>
    <h2>Original fetched HTML escaped for preservation</h2>
    <pre>{html.escape(original_text)}</pre>
  </main>
</body>
</html>
"""
    return body.encode("utf-8")


def update_manifest_json(path: Path, new_bytes: int, new_sha: str, new_visible: int) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data.get("entries", []):
        if entry.get("local_path") == REL_PATH:
            entry["bytes"] = new_bytes
            entry["sha256"] = new_sha
            entry["visible_text_bytes"] = str(new_visible)
            entry["repair_note"] = "Wrapped script-rendered Postman HTML in a readable provenance wrapper; original fetched HTML is preserved escaped in-file."
            entry["repaired_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True), encoding="utf-8")


def update_manifest_jsonl(path: Path, new_bytes: int, new_sha: str, new_visible: int) -> None:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get("local_path") == REL_PATH:
            entry["bytes"] = new_bytes
            entry["sha256"] = new_sha
            entry["visible_text_bytes"] = str(new_visible)
            entry["repair_note"] = "Wrapped script-rendered Postman HTML in a readable provenance wrapper; original fetched HTML is preserved escaped in-file."
            entry["repaired_at"] = datetime.now(timezone.utc).isoformat()
        rows.append(entry)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=True) for row in rows) + "\n", encoding="utf-8")


def update_dim_source_csv(path: Path, new_bytes: int, new_sha: str, new_visible: int) -> None:
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        fieldnames = reader.fieldnames or []
    for row in rows:
        if row.get("local_path") == REL_PATH:
            row["bytes"] = str(new_bytes)
            row["sha256"] = new_sha
            row["visible_text_bytes"] = str(new_visible)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def update_sqlite(path: Path, new_bytes: int, new_sha: str, new_visible: int) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        """
        UPDATE dim_source_document
           SET bytes = ?, sha256 = ?, visible_text_bytes = ?
         WHERE local_path = ?
        """,
        (str(new_bytes), new_sha, str(new_visible), REL_PATH),
    )
    conn.commit()
    conn.close()


def main() -> None:
    root = scenario_root()
    db_path = root / "output" / "sqlite" / f"{SCENARIO_ID}.sqlite"
    doc_path = root / REL_PATH
    raw = doc_path.read_bytes()
    if b"readable provenance wrapper" in raw:
        print("cheapshark_api_docs.html is already wrapped")
        return
    conn = sqlite3.connect(db_path)
    endpoints = cheapshark_endpoints(conn)
    conn.close()
    wrapped = build_wrapper(raw, endpoints)
    doc_path.write_bytes(wrapped)
    new_bytes = len(wrapped)
    new_sha = sha256_bytes(wrapped)
    new_visible = visible_text_bytes(wrapped)

    update_manifest_json(root / "output" / "documents" / "manifest.json", new_bytes, new_sha, new_visible)
    update_manifest_jsonl(root / "output" / "documents" / "manifest.jsonl", new_bytes, new_sha, new_visible)
    update_dim_source_csv(root / "output" / "datasets" / "tables" / "dim_source_document.csv", new_bytes, new_sha, new_visible)
    update_sqlite(db_path, new_bytes, new_sha, new_visible)

    print(
        json.dumps(
            {
                "path": REL_PATH,
                "bytes": new_bytes,
                "sha256": new_sha,
                "visible_text_bytes": new_visible,
                "endpoint_count": len(endpoints),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
