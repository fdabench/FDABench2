#!/usr/bin/env python3
import csv
import hashlib
import json
import math
import os
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
from bs4 import BeautifulSoup


SCENARIO = "us_respiratory_surveillance"
ROOT = Path("/data/DataScenarios/us_respiratory_surveillance")
OUT = ROOT / "output"
AUDIT = OUT / "audit"
DOCROOT = OUT / "documents"
DB = OUT / "sqlite" / "us_respiratory_surveillance.duckdb"

DOCDOC_IN = AUDIT / "dependency_register_docdoc.jsonl"
SEM_IN = AUDIT / "dependency_register_semantic.jsonl"
DOCDATA_IN = AUDIT / "dependency_register_docdata.jsonl"
DOCDATA_FALLBACK = AUDIT / "stage1_discovered_docs_us_respiratory_surveillance.json"

DOCDOC_OUT = AUDIT / "dependency_register_docdoc_clean.jsonl"
SEM_OUT = AUDIT / "dependency_register_semantic_clean.jsonl"
REPORT_OUT = AUDIT / "stage1_clean_us_respiratory_surveillance.json"

NEAR_TYPES = {"NEAR_DUP", "DUPLICATE", "FUZZY"}
GENERIC_TOKENS = {
    "year",
    "id",
    "name",
    "date",
    "code",
    "type",
    "status",
    "count",
    "url",
}
STOP = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "are",
    "was",
    "were",
    "has",
    "have",
    "not",
    "cdc",
    "gov",
    "www",
    "html",
    "pdf",
}


def read_jsonl(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def rel_path_to_abs(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def tokenize(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 1]


def visible_text(path):
    path = rel_path_to_abs(path)
    if not path.exists() or path.suffix.lower() == ".pdf":
        return ""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    text = raw.decode("utf-8", errors="ignore")
    if path.suffix.lower() in {".html", ".htm"}:
        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = soup.get_text(" ")
    return re.sub(r"\s+", " ", text).strip()


def shingles(tokens, k=8):
    if len(tokens) < k:
        return set()
    return {" ".join(tokens[i : i + k]) for i in range(len(tokens) - k + 1)}


def doc_group(path):
    return str(Path(path).parent)


def stem_for_format(path):
    name = Path(path).name.lower()
    for suffix in [
        ".visible_text.txt",
        ".extracted_text.txt",
        ".text.txt",
        ".html.txt",
        ".pdf.txt",
        ".txt",
        ".html",
        ".htm",
        ".pdf",
    ]:
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return Path(name).stem


def ext_kind(path):
    name = Path(path).name.lower()
    if name.endswith((".visible_text.txt", ".extracted_text.txt", ".html.txt", ".pdf.txt")):
        return "txt_extract"
    if name.endswith(".txt"):
        return "txt"
    if name.endswith((".html", ".htm")):
        return "html"
    if name.endswith(".pdf"):
        return "pdf"
    return Path(path).suffix.lower().lstrip(".")


def is_format_variant(a, b):
    if stem_for_format(a) != stem_for_format(b):
        return False
    kinds = {ext_kind(a), ext_kind(b)}
    return kinds in [{"html", "txt_extract"}, {"html", "txt"}, {"pdf", "txt_extract"}, {"pdf", "txt"}]


def chunk_base(path):
    stem = Path(path).stem.lower()
    return re.sub(r"[_-]\d{3,}(?=[_-]|$)", "_NNN", stem)


def has_chunk_token(path):
    return re.search(r"[_-]\d{3,}(?=[_-]|$)", Path(path).stem.lower()) is not None


def is_chunk_pair(a, b):
    return has_chunk_token(a) and has_chunk_token(b) and chunk_base(a) == chunk_base(b)


def article_code(path):
    m = re.search(r"(rr\d{4}a\d+|mm\d{4}a?\d*)", Path(path).name.lower())
    return m.group(1) if m else None


def residual_jaccard(a, b, doc_shingles, boilerplate):
    sa = doc_shingles.get(a, set()) - boilerplate.get(doc_group(a), set())
    sb = doc_shingles.get(b, set()) - boilerplate.get(doc_group(b), set())
    if not sa and not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def filename_tokens(path):
    stem = Path(path).stem.lower()
    return [t for t in re.split(r"[^a-z0-9]+", stem) if t]


def date_version_tokens(path):
    name = Path(path).stem.lower()
    out = []
    for m in re.finditer(r"(20\d{2})[_-](\d{2})", name):
        out.append((int(m.group(1)), int(m.group(2))))
    for m in re.finditer(r"\b(20\d{2})\b", name):
        out.append((int(m.group(1)), 0))
    for m in re.finditer(r"\b(?:rr|mm|han)(\d{4,5})(?:a\d+)?\b", name):
        tok = m.group(1)
        if len(tok) >= 4:
            out.append((2000 + int(tok[:2]), int(tok[2:4])))
    return sorted(set(out))


def shared_nondate_stem(a, b):
    ta = set(filename_tokens(a))
    tb = set(filename_tokens(b))
    drop = {str(y) for y in range(2020, 2031)} | {"2023", "2024", "2025", "2026"}
    shared = {t for t in (ta & tb) if t not in drop and not re.fullmatch(r"\d+", t)}
    return bool(shared) or bool(re.match(r"^[a-z]+", Path(a).stem.lower()).group(0) == re.match(r"^[a-z]+", Path(b).stem.lower()).group(0))


def is_series_edge(o):
    a, b = o["a"], o["b"]
    if Path(a).parent != Path(b).parent:
        return False
    if not shared_nondate_stem(a, b):
        return False
    ta, tb = date_version_tokens(a), date_version_tokens(b)
    return bool(ta and tb and ta != tb)


def parse_col(ref):
    if "." not in ref:
        return None, None
    table, col = ref.rsplit(".", 1)
    return table.strip('"'), col.strip('"')


def col_tokens(col):
    return [t for t in re.split(r"[^a-z0-9]+", col.lower()) if t]


def is_generic_col(col):
    toks = col_tokens(col)
    return bool(toks) and all(t in GENERIC_TOKENS for t in toks)


def infer_semantic(col):
    toks = set(col_tokens(col))
    s = "_".join(col_tokens(col))
    if "hhs" in toks and "region" in toks:
        return "hhs_region"
    if "state" in toks and ("code" in toks or "postal" in toks or "name" in toks):
        return "us_state"
    if "mmwr" in toks and "week" in toks:
        return "mmwr_week"
    if "mmwr" in toks and "year" in toks:
        return "year"
    if "age" in toks and "group" in toks:
        return "age_group"
    if "season" in toks:
        return "flu_season"
    if "pathogen" in toks:
        return "pathogen_code"
    if "subtype" in toks:
        return "virus_subtype_code"
    if "percent" in toks or "pct" in toks or s in {"ili", "wili"}:
        return "percentage"
    if "demographic" in toks:
        return "demographic_value"
    if "source" in toks and "id" in toks:
        return "source_dataset_id"
    if col.lower() in {"issue", "epiweek"}:
        return "epiweek"
    return None


def norm_value(v):
    if v is None:
        return None
    s = str(v).strip().lower()
    if not s or s in {"nan", "none", "null"}:
        return None
    return re.sub(r"\s+", " ", s)


def distinct_values(con, table, col, limit=10000):
    try:
        rows = con.execute(
            f'SELECT DISTINCT "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL LIMIT {limit}'
        ).fetchall()
    except Exception:
        return []
    return [norm_value(r[0]) for r in rows if norm_value(r[0]) is not None]


def to_floats(values):
    out = []
    for v in values:
        try:
            out.append(float(str(v).replace(",", "")))
        except ValueError:
            pass
    return out


def distribution_similar(v1, v2):
    f1, f2 = to_floats(v1), to_floats(v2)
    if len(f1) < 20 or len(f2) < 20:
        return False
    if len(f1) / max(len(v1), 1) < 0.8 or len(f2) / max(len(v2), 1) < 0.8:
        return False
    lo1, hi1 = min(f1), max(f1)
    lo2, hi2 = min(f2), max(f2)
    span = max(hi1, hi2) - min(lo1, lo2)
    if span == 0:
        return True
    overlap = max(0.0, min(hi1, hi2) - max(lo1, lo2)) / span
    med1 = sorted(f1)[len(f1) // 2]
    med2 = sorted(f2)[len(f2) // 2]
    return overlap >= 0.8 and abs(med1 - med2) <= 0.25 * span


def schema_match_keeps(con, o):
    lt, lc = parse_col(o.get("left", ""))
    rt, rc = parse_col(o.get("right", ""))
    if not all([lt, lc, rt, rc]):
        return False, "unparseable column ref"
    if is_generic_col(lc) or is_generic_col(rc):
        return False, "generic column"
    declared = o.get("semantic_type")
    il, ir = infer_semantic(lc), infer_semantic(rc)
    if il and ir and il != ir:
        return False, f"semantic mismatch {il}!={ir}"
    if declared and il and declared != "same_column_name" and il != declared:
        return False, f"left semantic {il}!={declared}"
    if declared and ir and declared != "same_column_name" and ir != declared:
        return False, f"right semantic {ir}!={declared}"
    v1, v2 = distinct_values(con, lt, lc), distinct_values(con, rt, rc)
    s1, s2 = set(v1), set(v2)
    overlap = len(s1 & s2) / max(1, min(len(s1), len(s2)))
    if overlap >= 0.5 or distribution_similar(v1, v2):
        return True, f"overlap={overlap:.4f}"
    return False, f"low overlap={overlap:.4f}"


def load_public_health_rows():
    path = OUT / "datasets" / "public_health_communication" / "tables" / "doc_inventory.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def docdata_candidates():
    if DOCDATA_IN.exists():
        return read_jsonl(DOCDATA_IN)
    if not DOCDATA_FALLBACK.exists():
        return []
    data = json.loads(DOCDATA_FALLBACK.read_text(encoding="utf-8"))
    return data.get("doc_data_discoveries", [])


def sample_docdata():
    candidates = docdata_candidates()
    if not candidates:
        return 0, 0.0
    rnd = random.Random(20260708)
    rows = candidates[:]
    rnd.shuffle(rows)
    rows = rows[:150]
    ph_rows = load_public_health_rows()
    corroborated = 0
    for o in rows:
        docs = []
        if o.get("doc"):
            docs.append(o["doc"])
        if o.get("doc_pattern"):
            pat = str(rel_path_to_abs(o["doc_pattern"]))
            docs.extend(str(p.relative_to(ROOT)) for p in sorted(Path("/").glob(pat.lstrip("/")))[:10])
        text = " ".join(visible_text(d) for d in docs).lower()
        fields = [str(x).lower() for x in o.get("fields", [])]
        hits = 0
        for field in fields:
            if field and re.search(r"\b" + re.escape(field) + r"\b", text):
                hits += 1
        if o.get("data_table", "").find("public_health_communication") >= 0:
            source_hint = ""
            if o.get("doc_pattern"):
                m = re.search(r"documents/[^/]+/([^/]+)/", o["doc_pattern"])
                source_hint = m.group(1) if m else ""
            vals = []
            for r in ph_rows:
                if not source_hint or r.get("source_id") == source_hint:
                    vals.extend([r.get("slice_key", ""), r.get("url", ""), r.get("kind", "")])
            if any(v and v.lower() in text for v in vals[:1000]):
                hits += 1
        if hits > 0:
            corroborated += 1
    return len(rows), round(corroborated / len(rows), 4)


def reference_resolved(o):
    a, b = o["a"], o["b"]
    bp = rel_path_to_abs(b)
    if not bp.exists() or DOCROOT not in bp.parents:
        return False
    href = ""
    m = re.search(r"href=([^;]+)", o.get("evidence", ""))
    if m:
        href = m.group(1)
    if not href:
        return True
    ap = rel_path_to_abs(a)
    if not ap.exists() or ap.suffix.lower() not in {".html", ".htm"}:
        return False
    try:
        soup = BeautifulSoup(ap.read_text(encoding="utf-8", errors="ignore"), "html.parser")
    except OSError:
        return False
    hrefs = {tag.get("href") for tag in soup.find_all("a") if tag.get("href")}
    return href in hrefs


def main():
    docdoc = read_jsonl(DOCDOC_IN)
    semantic = read_jsonl(SEM_IN)

    doc_paths = sorted({o.get("a") for o in docdoc if o.get("a")} | {o.get("b") for o in docdoc if o.get("b")})
    text = {p: visible_text(p) for p in doc_paths}
    doc_shingles = {p: shingles(tokenize(t)) for p, t in text.items()}
    group_counts = defaultdict(Counter)
    group_sizes = Counter()
    for p, sh in doc_shingles.items():
        group_sizes[doc_group(p)] += 1
        for s in sh:
            group_counts[doc_group(p)][s] += 1
    boilerplate = {}
    for g, c in group_counts.items():
        n = group_sizes[g]
        threshold = max(3, math.floor(n * 0.30) + 1)
        boilerplate[g] = {s for s, cnt in c.items() if cnt >= threshold}

    near_stats = {
        "in": 0,
        "format_variant": 0,
        "chunk_to_series": 0,
        "boilerplate_dropped": 0,
        "true_near_dup_kept": 0,
    }
    clean_docdoc = []
    series_in = 0
    series_kept = 0
    references = []

    for o in docdoc:
        typ = o.get("type")
        if typ in NEAR_TYPES:
            near_stats["in"] += 1
            a, b = o["a"], o["b"]
            new = dict(o)
            if is_format_variant(a, b):
                new["type"] = "FORMAT_VARIANT"
                new["dcmi_relation"] = "dcterms:hasFormat"
                new["needs_human"] = False
                new["evidence"] = o.get("evidence", "") + "; stage1_clean=format_variant_same_stem_source_extract"
                near_stats["format_variant"] += 1
                clean_docdoc.append(new)
            elif is_chunk_pair(a, b):
                new["type"] = "SERIES_PART"
                new["dcmi_relation"] = "dcterms:isPartOf"
                new["needs_human"] = False
                new["evidence"] = o.get("evidence", "") + "; stage1_clean=chunk_sequence_same_base"
                near_stats["chunk_to_series"] += 1
                clean_docdoc.append(new)
            else:
                jac = residual_jaccard(a, b, doc_shingles, boilerplate)
                if jac >= 0.85:
                    new["type"] = "NEAR_DUP"
                    new["dcmi_relation"] = "dcterms:relation"
                    new["needs_human"] = False
                    new["evidence"] = o.get("evidence", "") + f"; stage1_clean=residual_jaccard={jac:.4f}"
                    near_stats["true_near_dup_kept"] += 1
                    clean_docdoc.append(new)
                else:
                    near_stats["boilerplate_dropped"] += 1
            continue

        if typ == "SERIES":
            series_in += 1
            if is_series_edge(o):
                series_kept += 1
                new = dict(o)
                new["evidence"] = o.get("evidence", "") + "; stage1_clean=series_same_dir_shared_stem_progressive_token"
                clean_docdoc.append(new)
            continue

        if typ == "REFERENCES":
            references.append(o)
            if reference_resolved(o):
                clean_docdoc.append(o)
            continue

        clean_docdoc.append(o)

    con = duckdb.connect(str(DB), read_only=True)
    schema_in = 0
    schema_kept = 0
    clean_semantic = []
    for o in semantic:
        if o.get("relation") == "SCHEMA_MATCH":
            schema_in += 1
            keep, reason = schema_match_keeps(con, o)
            if keep:
                schema_kept += 1
                new = dict(o)
                new["evidence"] = o.get("evidence", "") + f"; stage1_clean={reason}"
                clean_semantic.append(new)
            continue
        clean_semantic.append(o)
    con.close()

    docdata_n, docdata_rate = sample_docdata()
    rnd = random.Random(20260708)
    ref_sample = references[:]
    rnd.shuffle(ref_sample)
    ref_sample = ref_sample[:100]
    ref_resolved = sum(1 for o in ref_sample if reference_resolved(o))

    write_jsonl(DOCDOC_OUT, clean_docdoc)
    write_jsonl(SEM_OUT, clean_semantic)

    report = {
        "scenario": SCENARIO,
        "near_dup": near_stats,
        "recheck": {
            "docdata_sampled": docdata_n,
            "docdata_corroborated_rate": docdata_rate,
            "schema_match_in": schema_in,
            "schema_match_kept": schema_kept,
            "series_in": series_in,
            "series_kept": series_kept,
            "references_sampled": len(ref_sample),
            "references_resolved": ref_resolved,
        },
        "clean_docdoc_edges": len(clean_docdoc),
        "clean_semantic_edges": len(clean_semantic),
    }
    REPORT_OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
