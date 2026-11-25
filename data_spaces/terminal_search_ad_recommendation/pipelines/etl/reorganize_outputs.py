
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path

SCENARIO_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = SCENARIO_DIR / "output"
SCENARIO_ID = "terminal_search_ad_recommendation"


DATASET_LAYERS: dict[str, str] = {
    "avazu_ctr":              "ad_event",
    "mind_news_rec":          "content_interaction",
    "movielens_small":        "content_interaction",
    "amazon_query_product":   "search_query",
    "fdroid_catalog":         "app_catalog",
    "itunes_search_api":      "app_catalog",
    "iab_audience_taxonomy":  "audience_taxonomy",
    "iab_content_taxonomy":   "audience_taxonomy",
}

DOCUMENT_DIR_MAP: dict[str, tuple[str, str]] = {
    "industry/openrtb":              ("industry_reference", "openrtb_spec"),
    "industry/iab_audience":         ("audience_taxonomy",  "iab_audience_taxonomy"),
    "industry/iab_content":          ("audience_taxonomy",  "iab_content_taxonomy"),
    "platform/google_ads":           ("platform_policy",    "google_ads_help"),
    "platform/apple_search_ads":     ("platform_policy",    "apple_search_ads_help"),
    "platform/huawei_appgallery":    ("platform_policy",    "huawei_appgallery_dev"),
    "regulation/cac":                ("regulation",         "cac_personal_info"),
    "regulation/cn_ad_law":          ("regulation",         "cn_internet_ad_regulation"),
    "regulation/apple_att":          ("regulation",         "apple_att_framework"),
    "regulation/gdpr_adtech":        ("regulation",         "gdpr_adtech_guidance"),
    "methodology/onedata":           ("methodology_reference", "alibaba_onedata"),
    "methodology/huawei_datagov":    ("methodology_reference", "huawei_datagov"),
    "methodology/dbt":               ("methodology_reference", "dbt_docs"),
    "methodology/feast":             ("methodology_reference", "feast_docs"),
}

RAW_MAP: dict[str, list[tuple[Path, str]]] = {
    "avazu_ctr":            [(SCENARIO_DIR / "cache" / "avazu_ctr" / "Avazu_x1.zip",
                              "Avazu_x1.zip")],
    "mind_news_rec":        [(SCENARIO_DIR / "cache" / "mind_news_rec" / "MIND_small_x1.zip",
                              "MIND_small_x1.zip")],
}

TABLE_FILES: dict[str, list[str]] = {
    "avazu_ctr":             ["avazu_train_sample.csv"],
    "mind_news_rec":         ["mind_news.csv", "mind_impressions.csv"],
    "movielens_small":       ["movies.csv", "ratings.csv", "tags.csv", "links.csv"],
    "amazon_query_product":  ["esci_examples.csv"],
    "fdroid_catalog":        ["fdroid_apps.csv"],
    "itunes_search_api":     ["itunes_apps.csv"],
    "iab_audience_taxonomy": ["iab_audience_taxonomy.csv"],
    "iab_content_taxonomy":  ["iab_content_taxonomy.csv"],
}


def sha16(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def move_file(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    ensure_dir(dst.parent)
    if dst.exists():
        return True
    shutil.move(str(src), str(dst))
    return True


def copy_file(src: Path, dst: Path) -> bool:
    if not src.exists():
        return False
    ensure_dir(dst.parent)
    if dst.exists():
        return True
    shutil.copy2(str(src), str(dst))
    return True


def append_jsonl(path: Path, record: dict) -> None:
    ensure_dir(path.parent)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def step_sqlite() -> dict:
    src = OUTPUT_DIR / "schema" / "schema.sqlite"
    sqlite_dir = ensure_dir(OUTPUT_DIR / "sqlite")
    dst = sqlite_dir / f"{SCENARIO_ID}.sqlite"
    if dst.exists():
        return {"step": "sqlite", "status": "already_present", "path": str(dst.relative_to(SCENARIO_DIR))}
    if not src.exists():
        return {"step": "sqlite", "status": "missing_source", "path": str(src.relative_to(SCENARIO_DIR))}
    shutil.move(str(src), str(dst))
    for suffix in ("-wal", "-shm"):
        sibling = src.with_name(src.name + suffix)
        if sibling.exists():
            shutil.move(str(sibling), str(dst.with_name(dst.name + suffix)))
    return {"step": "sqlite", "status": "moved", "path": str(dst.relative_to(SCENARIO_DIR))}


def step_datasets() -> list[dict]:
    results = []
    for source_id, layer in DATASET_LAYERS.items():
        old_dir = OUTPUT_DIR / "datasets" / source_id
        if not old_dir.exists():
            results.append({"source_id": source_id, "status": "missing"})
            continue
        layer_dir = ensure_dir(OUTPUT_DIR / "datasets" / layer)
        tables_dir = ensure_dir(layer_dir / "tables" / source_id)
        raw_dir = ensure_dir(layer_dir / "raw" / source_id)

        moved_tables, moved_raw = [], []

        for fname in TABLE_FILES.get(source_id, []):
            src = old_dir / fname
            dst = tables_dir / fname
            if move_file(src, dst):
                moved_tables.append(fname)

        for src, name in RAW_MAP.get(source_id, []):
            dst = raw_dir / name
            if copy_file(src, dst):
                moved_raw.append(name)

        if source_id == "amazon_query_product":
            parq = old_dir / "esci_examples.parquet"
            if move_file(parq, raw_dir / "esci_examples.parquet"):
                moved_raw.append("esci_examples.parquet")
        if source_id == "fdroid_catalog":
            idx = old_dir / "index-v1.json"
            if move_file(idx, raw_dir / "index-v1.json"):
                moved_raw.append("index-v1.json")
        if source_id == "itunes_search_api":
            raw_subdir = old_dir / "raw"
            if raw_subdir.exists():
                for jf in raw_subdir.glob("*.json"):
                    if move_file(jf, raw_dir / jf.name):
                        moved_raw.append(jf.name)
                try:
                    raw_subdir.rmdir()
                except OSError:
                    pass
        if source_id == "mind_news_rec":
            raw_subdir = old_dir / "raw"
            if raw_subdir.exists():
                shutil.rmtree(raw_subdir)
                moved_raw.append("(pre-extracted contents removed; canonical zip in raw/)")
        if source_id in ("iab_audience_taxonomy", "iab_content_taxonomy"):
            tsv_name = {
                "iab_audience_taxonomy": "audience-taxonomy-1.1.tsv",
                "iab_content_taxonomy":  "content-taxonomy-3.0.tsv",
            }[source_id]
            src = OUTPUT_DIR / "documents" / "industry" / "iab_audience" / tsv_name
            if copy_file(src, raw_dir / tsv_name):
                moved_raw.append(tsv_name)

        old_manifest = old_dir / "manifest.json"
        manifest_path = layer_dir / "_manifest.jsonl"
        if old_manifest.exists():
            data = json.loads(old_manifest.read_text(encoding="utf-8"))
            now = data.get("fetched_at") or dt.datetime.now(dt.timezone.utc).isoformat()
            fetch_url = data.get("fetch_url", "")
            license_str = data.get("license", "")
            for f in data.get("files", []):
                old_path = Path(f["path"])
                fname = old_path.name
                if fname in TABLE_FILES.get(source_id, []):
                    new_path = f"output/datasets/{layer}/tables/{source_id}/{fname}"
                else:
                    new_path = f"output/datasets/{layer}/raw/{source_id}/{fname}"
                record = {
                    "source_id": source_id,
                    "slice_key": f"snapshot_{now[:10]}_{fname}",
                    "status": "ok",
                    "retrieved_at": now,
                    "url": f.get("source_url") or fetch_url,
                    "path": new_path,
                    "kind": f.get("kind", ""),
                    "bytes": f.get("bytes", 0),
                    "sha16": f.get("sha256", "")[:16] if f.get("sha256") else "",
                    "license": license_str,
                }
                if "row_count" in f:
                    record["row_count"] = f["row_count"]
                if data.get("notes"):
                    record["notes"] = data["notes"]
                append_jsonl(manifest_path, record)
            old_manifest.unlink()

        try:
            old_dir.rmdir()
        except OSError:
            pass

        results.append({
            "source_id": source_id,
            "layer": layer,
            "tables": moved_tables,
            "raw": moved_raw,
        })
    return results


def step_documents() -> list[dict]:
    results = []
    for old_rel, (layer, source_id) in DOCUMENT_DIR_MAP.items():
        old_dir = OUTPUT_DIR / "documents" / old_rel
        if not old_dir.exists():
            results.append({"source_id": source_id, "status": "missing"})
            continue
        new_dir = ensure_dir(OUTPUT_DIR / "documents" / layer / source_id)
        manifest_path = new_dir / "_manifest.jsonl"
        moved = []
        for f in old_dir.iterdir():
            if f.is_file():
                dst = new_dir / f.name
                if move_file(f, dst):
                    moved.append(f.name)
                    record = {
                        "source_id": source_id,
                        "slice_key": f.stem,
                        "status": "ok",
                        "retrieved_at": dt.datetime.fromtimestamp(
                            dst.stat().st_mtime, tz=dt.timezone.utc).isoformat(),
                        "path": str(dst.relative_to(SCENARIO_DIR)),
                        "kind": dst.suffix.lstrip(".") or "bin",
                        "bytes": dst.stat().st_size,
                        "sha16": sha16(dst),
                    }
                    append_jsonl(manifest_path, record)
        try:
            old_dir.rmdir()
        except OSError:
            pass
        results.append({"source_id": source_id, "layer": layer, "moved": moved})
    for parent in ["industry", "platform", "regulation", "methodology"]:
        d = OUTPUT_DIR / "documents" / parent
        if d.exists():
            try:
                d.rmdir()
            except OSError:
                pass
    return results


def main() -> int:
    report = {
        "scenario_id": SCENARIO_ID,
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "sqlite": step_sqlite(),
        "datasets": step_datasets(),
        "documents": step_documents(),
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    out_path = OUTPUT_DIR / "summary" / "reorganize_report.json"
    ensure_dir(out_path.parent)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
