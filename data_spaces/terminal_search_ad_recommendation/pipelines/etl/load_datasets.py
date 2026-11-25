
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlencode

import requests

from _common import (
    DATA_DIR,
    SCENARIO_DIR,
    CACHE_DIR,
    DATASET_LAYERS,
    ensure_dir,
    http_get,
    tables_dir,
    raw_dir,
)

SCENARIO_ID = "terminal_search_ad_recommendation"


def _sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(source_id: str, *, fetch_url: str, license: str,
                   files: list[dict], notes: str | None = None) -> Path:
    out_dir = tables_dir(source_id)
    ensure_dir(out_dir)
    path = out_dir / "manifest.json"
    payload = {
        "scenario_id": SCENARIO_ID,
        "source_id": source_id,
        "layer": DATASET_LAYERS[source_id],
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "fetch_url": fetch_url,
        "license": license,
        "files": files,
    }
    if notes:
        payload["notes"] = notes
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    _append_layer_manifest(source_id, fetch_url=fetch_url, license=license,
                           files=files, notes=notes)
    return path


def _append_layer_manifest(source_id: str, *, fetch_url: str, license: str,
                           files: list[dict], notes: str | None) -> None:
    layer = DATASET_LAYERS[source_id]
    layer_dir = DATA_DIR / layer
    ensure_dir(layer_dir)
    manifest_path = layer_dir / "_manifest.jsonl"
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    table_names = {tables_dir(source_id) / f.get("path", "").split("/")[-1] for f in files}
    with open(manifest_path, "a", encoding="utf-8") as fh:
        for f in files:
            fname = Path(f["path"]).name
            kind = f.get("kind", "")
            is_table = "/tables/" in f["path"]
            record = {
                "source_id": source_id,
                "slice_key": f"snapshot_{now[:10]}_{fname}",
                "status": "ok",
                "retrieved_at": now,
                "url": f.get("source_url") or fetch_url,
                "path": f["path"],
                "kind": kind,
                "bytes": f.get("bytes", 0),
                "sha16": (f.get("sha256") or "")[:16],
                "license": license,
            }
            if "row_count" in f:
                record["row_count"] = f["row_count"]
            if notes:
                record["notes"] = notes
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _file_entry(p: Path, *, kind: str, row_count: int | None = None,
                source_url: str | None = None) -> dict:
    entry = {
        "path": str(p.relative_to(SCENARIO_DIR)),
        "kind": kind,
        "bytes": p.stat().st_size,
        "sha256": _sha256_of_file(p),
    }
    if row_count is not None:
        entry["row_count"] = row_count
    if source_url:
        entry["source_url"] = source_url
    return entry


def _download(url: str, dst: Path, *, chunk: int = 1 << 20,
              timeout: int = 600) -> Path:
    ensure_dir(dst.parent)
    with requests.get(url, stream=True, timeout=timeout,
                      headers={"User-Agent": "datacollect-bot"},
                      allow_redirects=True) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", "0"))
        n = 0
        with open(dst, "wb") as fh:
            for buf in resp.iter_content(chunk_size=chunk):
                if not buf:
                    continue
                fh.write(buf)
                n += len(buf)
        if total and n != total:
            raise RuntimeError(f"size mismatch: got {n}, expected {total}")
    return dst


AVAZU_URL = "https://huggingface.co/datasets/reczoo/Avazu_x1/resolve/main/Avazu_x1.zip"
AVAZU_SAMPLE_ROWS = 200_000

AVAZU_X1_FEAT_MAP: list[tuple[str, str]] = [
    ("feat_1", "hour"),
    ("feat_2", "C1"),
    ("feat_3", "banner_pos"),
    ("feat_4", "site_id"),
    ("feat_5", "site_domain"),
    ("feat_6", "site_category"),
    ("feat_7", "app_id"),
    ("feat_8", "app_domain"),
    ("feat_9", "app_category"),
    ("feat_10", "device_id"),
    ("feat_11", "device_ip"),
    ("feat_12", "device_model"),
    ("feat_13", "device_type"),
    ("feat_14", "device_conn_type"),
    ("feat_15", "C14"),
    ("feat_16", "C15"),
    ("feat_17", "C16"),
    ("feat_18", "C17"),
    ("feat_19", "C18"),
    ("feat_20", "C19"),
    ("feat_21", "C20"),
    ("feat_22", "C21"),
]


def load_avazu_ctr() -> dict:
    source_id = "avazu_ctr"
    out_dir = ensure_dir(tables_dir(source_id))
    cache_zip = ensure_dir(CACHE_DIR / source_id) / "Avazu_x1.zip"

    if not cache_zip.exists() or cache_zip.stat().st_size < 600_000_000:
        print(f"  [avazu] downloading {AVAZU_URL} -> {cache_zip} (~624 MB)", flush=True)
        _download(AVAZU_URL, cache_zip)

    print(f"  [avazu] sampling first {AVAZU_SAMPLE_ROWS} rows from train.csv", flush=True)
    with zipfile.ZipFile(cache_zip) as zf:
        names = zf.namelist()
        train_name = next((n for n in names if n.endswith("train.csv")), None)
        if train_name is None:
            raise RuntimeError(f"no train.csv in zip; got {names!r}")
        sample_path = out_dir / "avazu_train_sample.csv"
        rows_written = 0
        with zf.open(train_name, "r") as fh, open(sample_path, "w",
                                                  encoding="utf-8", newline="") as out_fh:
            reader = csv.reader(io.TextIOWrapper(fh, encoding="utf-8"))
            writer = csv.writer(out_fh)
            header_in = next(reader)
            canonical = ["click"]
            for fname, _ in AVAZU_X1_FEAT_MAP:
                cname = dict(AVAZU_X1_FEAT_MAP)[fname]
                canonical.append(cname)
            writer.writerow(canonical + ["_source_id"])
            for row in reader:
                writer.writerow(row + [source_id])
                rows_written += 1
                if rows_written >= AVAZU_SAMPLE_ROWS:
                    break

    files = [_file_entry(sample_path, kind="csv",
                         row_count=rows_written, source_url=AVAZU_URL)]
    manifest = write_manifest(
        source_id,
        fetch_url=AVAZU_URL,
        license="research_use_only_per_kaggle_competition_rules",
        files=files,
        notes=(
            f"Sampled first {AVAZU_SAMPLE_ROWS} rows from train.csv. "
            f"RecZoo's Avazu_x1 anonymizes the original Kaggle field values "
            f"into integer indices but preserves field ORDER. We rename "
            f"feat_1..feat_22 to the canonical Kaggle column names "
            f"(hour, C1, banner_pos, site_id, ..., C21) as documented at "
            f"https://www.kaggle.com/c/avazu-ctr-prediction/data — values "
            f"are RecZoo interned integers, not original Kaggle hashes."
        ),
    )
    return {
        "source_id": source_id,
        "status": "ok",
        "rows_written": rows_written,
        "outputs": [str(p.relative_to(SCENARIO_DIR)) for p in [sample_path]],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


MIND_URL = "https://huggingface.co/datasets/reczoo/MIND_small_x1/resolve/main/MIND_small_x1.zip"


MIND_IMPRESSIONS_SAMPLE = 200_000


def load_mind_news_rec() -> dict:
    source_id = "mind_news_rec"
    out_dir = ensure_dir(tables_dir(source_id))
    cache_zip = ensure_dir(CACHE_DIR / source_id) / "MIND_small_x1.zip"

    if not cache_zip.exists() or cache_zip.stat().st_size < 250_000_000:
        print(f"  [mind] downloading {MIND_URL} -> {cache_zip} (~258 MB)", flush=True)
        _download(MIND_URL, cache_zip)


    file_entries: list[dict] = []

    news_csv = out_dir / "mind_news.csv"
    news_cols = ["news_id", "cat", "sub_cat", "title_entities",
                 "abstract_entities", "title", "abstract"]
    news_count = 0
    print(f"  [mind] streaming news_corpus.tsv -> mind_news.csv", flush=True)
    with zipfile.ZipFile(cache_zip) as zf, zf.open("news_corpus.tsv") as fh, \
            open(news_csv, "w", encoding="utf-8", newline="") as out_fh:
        text = io.TextIOWrapper(fh, encoding="utf-8")
        writer = csv.writer(out_fh)
        header_in = next(text).rstrip("\n").split("\t")
        if header_in != news_cols:
            raise RuntimeError(
                f"news_corpus.tsv header mismatch: expected {news_cols!r}, "
                f"got {header_in!r}"
            )
        writer.writerow(news_cols + ["_source_id"])
        for line in text:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < len(news_cols):
                parts += [""] * (len(news_cols) - len(parts))
            writer.writerow(parts[:len(news_cols)] + [source_id])
            news_count += 1

    imp_csv = out_dir / "mind_impressions.csv"
    imp_cols = ["imp_id", "click", "hour", "user_id", "news_id", "cat",
                "sub_cat", "title_entities", "abstract_entities",
                "news_his", "cat_his", "subcat_his"]
    imp_count = 0
    print(f"  [mind] streaming train.csv first {MIND_IMPRESSIONS_SAMPLE} rows -> mind_impressions.csv", flush=True)
    with zipfile.ZipFile(cache_zip) as zf, zf.open("train.csv") as fh, \
            open(imp_csv, "w", encoding="utf-8", newline="") as out_fh:
        text = io.TextIOWrapper(fh, encoding="utf-8")
        reader = csv.reader(text)
        writer = csv.writer(out_fh)
        header_in = next(reader)
        if header_in != imp_cols:
            raise RuntimeError(
                f"train.csv header mismatch: expected {imp_cols!r}, "
                f"got {header_in!r}"
            )
        writer.writerow(imp_cols + ["_source_id"])
        for row in reader:
            writer.writerow(row + [source_id])
            imp_count += 1
            if imp_count >= MIND_IMPRESSIONS_SAMPLE:
                break

    file_entries.append(_file_entry(news_csv, kind="csv",
                                    row_count=news_count, source_url=MIND_URL))
    file_entries.append(_file_entry(imp_csv, kind="csv",
                                    row_count=imp_count, source_url=MIND_URL))
    manifest = write_manifest(
        source_id,
        fetch_url=MIND_URL,
        license="ms_research_license_non_commercial",
        files=file_entries,
        notes=(
            f"news_corpus.tsv -> mind_news.csv (full, {news_count} rows). "
            f"train.csv -> mind_impressions.csv (first {imp_count} rows of "
            f"~4.2 GB original; pre-joined CTR format with news features and "
            f"user click history). Field `hour` is a coarse bucket "
            f"(e.g. '9AM'), not a real timestamp. `title_entities` and "
            f"`abstract_entities` are caret-separated Wikidata Q-IDs."
        ),
    )
    return {
        "source_id": source_id,
        "status": "ok",
        "rows_written": news_count + imp_count,
        "outputs": [str(p.relative_to(SCENARIO_DIR)) for p in [news_csv, imp_csv]],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


MOVIELENS_BASE = "https://huggingface.co/datasets/johnidouglas/movie_lens_small_latest/resolve/main"
MOVIELENS_FILES = ["movies.csv", "ratings.csv", "tags.csv", "links.csv"]


def load_movielens_small() -> dict:
    source_id = "movielens_small"
    out_dir = ensure_dir(tables_dir(source_id))
    raw_out = ensure_dir(raw_dir(source_id))
    file_entries = []
    total_rows = 0

    for fname in MOVIELENS_FILES:
        src_url = f"{MOVIELENS_BASE}/{fname}"
        raw_path = raw_out / fname
        print(f"  [movielens] {src_url}", flush=True)
        _download(src_url, raw_path)

        clean_path = out_dir / fname
        rows = 0
        with open(raw_path, "r", encoding="utf-8") as fh, open(clean_path, "w",
                                                                encoding="utf-8", newline="") as out_fh:
            reader = csv.reader(fh)
            writer = csv.writer(out_fh)
            header = next(reader)
            writer.writerow(header + ["_source_id"])
            for row in reader:
                writer.writerow(row + [source_id])
                rows += 1
        total_rows += rows
        file_entries.append(_file_entry(clean_path, kind="csv",
                                        row_count=rows, source_url=src_url))
        file_entries.append(_file_entry(raw_path, kind="csv",
                                        row_count=rows, source_url=src_url))

    manifest = write_manifest(
        source_id,
        fetch_url=MOVIELENS_BASE,
        license="grouplens_research_use",
        files=file_entries,
        notes="ml-latest-small variant (~100K ratings). Same schema as ml-25m.",
    )
    return {
        "source_id": source_id,
        "status": "ok",
        "rows_written": total_rows,
        "outputs": [e["path"] for e in file_entries],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


ESCI_URL = (
    "https://media.githubusercontent.com/media/amazon-science/esci-data/main/"
    "shopping_queries_dataset/shopping_queries_dataset_examples.parquet"
)


def load_amazon_query_product() -> dict:
    source_id = "amazon_query_product"
    out_dir = ensure_dir(tables_dir(source_id))
    raw_out = ensure_dir(raw_dir(source_id))
    parquet_path = raw_out / "esci_examples.parquet"

    print(f"  [esci] downloading {ESCI_URL} -> {parquet_path} (~51 MB)", flush=True)
    _download(ESCI_URL, parquet_path)

    import pyarrow.parquet as pq
    table = pq.read_table(parquet_path)
    df = table.to_pandas()
    df["_source_id"] = source_id
    csv_path = out_dir / "esci_examples.csv"
    df.to_csv(csv_path, index=False)
    rows = len(df)

    file_entries = [
        _file_entry(parquet_path, kind="parquet", row_count=rows, source_url=ESCI_URL),
        _file_entry(csv_path, kind="csv", row_count=rows, source_url=ESCI_URL),
    ]
    manifest = write_manifest(
        source_id,
        fetch_url=ESCI_URL,
        license="Apache_2_0",
        files=file_entries,
        notes=f"Examples subset, {rows} rows. Columns: {list(df.columns)}",
    )
    return {
        "source_id": source_id,
        "status": "ok",
        "rows_written": rows,
        "outputs": [e["path"] for e in file_entries],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


FDROID_URL = "https://f-droid.org/repo/index-v1.json"


def load_fdroid_catalog() -> dict:
    source_id = "fdroid_catalog"
    out_dir = ensure_dir(tables_dir(source_id))
    raw_out = ensure_dir(raw_dir(source_id))
    raw_json = raw_out / "index-v1.json"

    print(f"  [fdroid] downloading {FDROID_URL} -> {raw_json} (~49 MB)", flush=True)
    _download(FDROID_URL, raw_json)

    payload = json.loads(raw_json.read_text(encoding="utf-8"))
    apps = payload.get("apps", [])
    csv_path = out_dir / "fdroid_apps.csv"
    cols = [
        "packageName", "name", "summary", "description", "license",
        "categories", "authorName", "webSite", "sourceCode", "issueTracker",
        "translation", "donate", "added", "lastUpdated",
        "suggestedVersionName", "suggestedVersionCode",
    ]
    rows = 0
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols + ["_source_id"])
        for app in apps:
            row = []
            for c in cols:
                v = app.get(c, "")
                if isinstance(v, list):
                    v = "|".join(str(x) for x in v)
                row.append(v)
            w.writerow(row + [source_id])
            rows += 1

    file_entries = [
        _file_entry(raw_json, kind="json", row_count=rows, source_url=FDROID_URL),
        _file_entry(csv_path, kind="csv", row_count=rows, source_url=FDROID_URL),
    ]
    manifest = write_manifest(
        source_id,
        fetch_url=FDROID_URL,
        license="per_app_GPL_AGPL_etc",
        files=file_entries,
        notes=f"{rows} F-Droid apps. Categories pipe-joined.",
    )
    return {
        "source_id": source_id,
        "status": "ok",
        "rows_written": rows,
        "outputs": [e["path"] for e in file_entries],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


ITUNES_SEARCH_URL = "https://itunes.apple.com/search"

ITUNES_SEED_TERMS = [
    "weather", "music", "fitness", "calendar", "news",
    "photo", "camera", "translate", "navigation", "calculator",
    "podcast", "video", "messaging", "email", "browser",
    "games", "puzzle", "sports", "cooking", "shopping",
    "banking", "stocks", "crypto", "travel", "hotel",
    "flight", "language learning", "education", "kids", "books",
    "reader", "notes", "todo", "habit", "meditation",
    "running", "cycling", "yoga", "diet", "nutrition",
    "scanner", "pdf", "office", "spreadsheet", "presentation",
    "drawing", "design", "video editor", "audio editor", "podcast player",
]


def _itunes_query(term: str, *, country: str = "us", limit: int = 30) -> list[dict]:
    params = {
        "term": term, "country": country,
        "entity": "software", "limit": str(limit), "media": "software",
    }
    url = f"{ITUNES_SEARCH_URL}?{urlencode(params)}"
    resp = requests.get(url, timeout=30,
                        headers={"User-Agent": "datacollect-bot"})
    resp.raise_for_status()
    return resp.json().get("results", [])


def load_itunes_search_api() -> dict:
    source_id = "itunes_search_api"
    out_dir = ensure_dir(tables_dir(source_id))
    raw_out = ensure_dir(raw_dir(source_id))
    csv_path = out_dir / "itunes_apps.csv"

    seen = {}
    raw_responses_dir = raw_out
    for i, term in enumerate(ITUNES_SEED_TERMS):
        try:
            results = _itunes_query(term, country="us", limit=30)
        except Exception as exc:
            print(f"  [itunes] term={term!r} failed: {exc}", flush=True)
            results = []
        raw_path = raw_responses_dir / f"{i:02d}_{term.replace(' ', '_')}.json"
        raw_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
        for r in results:
            tid = r.get("trackId")
            if tid and tid not in seen:
                seen[tid] = r
        time.sleep(2.5)

    cols = [
        "trackId", "trackName", "bundleId", "sellerName", "primaryGenreName",
        "genres", "contentAdvisoryRating", "price", "currency",
        "averageUserRating", "userRatingCount", "releaseDate",
        "currentVersionReleaseDate", "version", "fileSizeBytes",
        "minimumOsVersion", "supportedDevices", "languageCodesISO2A",
        "trackContentRating", "isGameCenterEnabled",
    ]
    rows = 0
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols + ["_source_id"])
        for app in seen.values():
            row = []
            for c in cols:
                v = app.get(c, "")
                if isinstance(v, list):
                    v = "|".join(str(x) for x in v)
                row.append(v)
            w.writerow(row + [source_id])
            rows += 1

    file_entries = [_file_entry(csv_path, kind="csv", row_count=rows,
                                source_url=ITUNES_SEARCH_URL)]
    manifest = write_manifest(
        source_id,
        fetch_url=ITUNES_SEARCH_URL,
        license="apple_terms_metadata_display",
        files=file_entries,
        notes=(
            f"{rows} unique iOS apps from {len(ITUNES_SEED_TERMS)} category-seed "
            "queries (country=us, limit=30 per term). Raw JSON responses cached "
            "under raw/ for full provenance."
        ),
    )
    return {
        "source_id": source_id,
        "status": "ok",
        "rows_written": rows,
        "outputs": [e["path"] for e in file_entries],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


IAB_AUDIENCE_TSV = SCENARIO_DIR / "output" / "datasets" / "audience_taxonomy" / "raw" / "iab_audience_taxonomy" / "audience-taxonomy-1.1.tsv"
IAB_CONTENT_TSV = SCENARIO_DIR / "output" / "datasets" / "audience_taxonomy" / "raw" / "iab_content_taxonomy" / "content-taxonomy-3.0.tsv"


def _emit_taxonomy_csv(source_id: str, src_tsv: Path,
                       fetch_url: str, license_str: str) -> dict:
    out_dir = ensure_dir(tables_dir(source_id))
    csv_path = out_dir / f"{source_id}.csv"

    if not src_tsv.exists():
        return {
            "source_id": source_id, "status": "skipped",
            "reason": f"phase-1 capture missing: {src_tsv.relative_to(SCENARIO_DIR)}",
        }

    rows = 0
    with open(src_tsv, "r", encoding="utf-8") as fh, open(csv_path, "w",
                                                            encoding="utf-8", newline="") as out_fh:
        reader = csv.reader(fh, delimiter="\t")
        writer = csv.writer(out_fh)
        header = next(reader)
        if not any("Unique ID" == c.strip() for c in header):
            header = next(reader)
        norm_header = [h.strip().lower().replace(" ", "_") for h in header]
        writer.writerow(norm_header + ["_source_id"])
        for row in reader:
            if not any(row):
                continue
            writer.writerow(row + [source_id])
            rows += 1

    file_entries = [_file_entry(csv_path, kind="csv", row_count=rows,
                                source_url=fetch_url)]
    manifest = write_manifest(
        source_id,
        fetch_url=fetch_url,
        license=license_str,
        files=file_entries,
        notes=f"Re-emit of Phase-1 IAB TSV capture ({src_tsv.relative_to(SCENARIO_DIR)}).",
    )
    return {
        "source_id": source_id, "status": "ok", "rows_written": rows,
        "outputs": [e["path"] for e in file_entries],
        "manifest": str(manifest.relative_to(SCENARIO_DIR)),
    }


def load_iab_audience_taxonomy() -> dict:
    return _emit_taxonomy_csv(
        "iab_audience_taxonomy",
        IAB_AUDIENCE_TSV,
        "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/Audience%20Taxonomies/Audience%20Taxonomy%201.1.tsv",
        "iab_tech_lab_public_taxonomy",
    )


def load_iab_content_taxonomy() -> dict:
    return _emit_taxonomy_csv(
        "iab_content_taxonomy",
        IAB_CONTENT_TSV,
        "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/Content%20Taxonomies/Content%20Taxonomy%203.0.tsv",
        "iab_tech_lab_public_taxonomy",
    )


def load_criteo_attribution() -> dict:
    raise NotImplementedError(
        "Criteo Attribution Modeling for Bidding Dataset — go.criteo.net "
        "distribution URL returns 404 as of 2026-05-21 and no public mirror "
        "with the same column schema is reachable. Source is recorded in "
        "sources.yaml but cannot be loaded without Criteo restoring the link."
    )


def load_outbrain_click() -> dict:
    raise NotImplementedError(
        "Outbrain Click Prediction (~10 GB) is Kaggle competition data and "
        "has no public mirror. Requires accepting competition rules + Kaggle "
        "CLI auth."
    )


def load_criteo_sscl() -> dict:
    raise NotImplementedError(
        "criteo_sscl renamed to criteo_attribution in v3 source list."
    )


def load_google_play_catalog() -> dict:
    raise NotImplementedError(
        "google_play_catalog dropped in v3 — replaced by fdroid_catalog. "
        "The Kaggle 'lava18/google-play-store-apps' set requires authentication."
    )


def load_apple_appstore_catalog() -> dict:
    raise NotImplementedError(
        "apple_appstore_catalog dropped in v3 — replaced by itunes_search_api. "
        "The Kaggle 'ramamet4/...' set requires authentication."
    )


def load_movielens_25m() -> dict:
    raise NotImplementedError(
        "movielens_25m: grouplens.org direct download timed out; v3 uses "
        "movielens_small via HF mirror instead."
    )


REGISTRY: dict[str, Callable[[], dict]] = {
    "avazu_ctr":               load_avazu_ctr,
    "mind_news_rec":           load_mind_news_rec,
    "movielens_small":         load_movielens_small,
    "amazon_query_product":    load_amazon_query_product,
    "fdroid_catalog":          load_fdroid_catalog,
    "itunes_search_api":       load_itunes_search_api,
    "iab_audience_taxonomy":   load_iab_audience_taxonomy,
    "iab_content_taxonomy":    load_iab_content_taxonomy,
    "criteo_attribution":      load_criteo_attribution,
    "criteo_sscl":             load_criteo_sscl,
    "outbrain_click":          load_outbrain_click,
    "google_play_catalog":     load_google_play_catalog,
    "apple_appstore_catalog":  load_apple_appstore_catalog,
    "movielens_25m":           load_movielens_25m,
}
