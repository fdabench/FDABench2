#!/usr/bin/env python3
import hashlib
import json
import os
import random
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
AUDIT = OUT / "audit"
DOCS = OUT / "documents"
DB = OUT / "sqlite" / "ofac_sanctions.duckdb"

DOCDOC_IN = AUDIT / "dependency_register_docdoc.jsonl"
SEM_IN = AUDIT / "dependency_register_semantic.jsonl"
DOCDATA_IN = AUDIT / "dependency_register_docdata.jsonl"
DOCDOC_CLEAN = AUDIT / "dependency_register_docdoc_clean.jsonl"
SEM_CLEAN = AUDIT / "dependency_register_semantic_clean.jsonl"
REPORT = AUDIT / "stage1_clean_ofac_sanctions.json"

TOKEN_RE = re.compile(r"[a-z0-9]+")
DATE_RE = re.compile(r"(?:19|20)\d{2}[-_./]?\d{2}[-_./]?\d{2}|(?:19|20)\d{2}")
CHUNK_RE = re.compile(r"(^|_)\d{3,}(_|$)")
GENERIC_COLS = {
    "year", "id", "uid", "name", "date", "code", "type", "status", "count",
    "url", "source", "source_id", "path", "text", "value", "raw", "month",
    "city", "postal_code", "state_province",
}
GENERIC_SEMANTIC_TYPES = {
    "data_source_identifier", "date", "file_path", "url", "text",
    "address_uid_identifier", "alias_uid_identifier",
}


def read_jsonl(path):
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def rel_to_abs(rel):
    rel = str(rel)
    if rel.startswith("output/"):
        return ROOT / rel
    return OUT / rel if rel.startswith("documents/") else ROOT / rel


def doc_abs(rel):
    return rel_to_abs(rel)


def norm_tokens(s):
    return TOKEN_RE.findall((s or "").lower())


def norm_line(s):
    return " ".join(norm_tokens(s))


def shingles(tokens, n=5):
    if len(tokens) < n:
        return set(tokens)
    return {" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)}


def strip_visible_text_suffix(name):
    if name.endswith(".visible_text.txt"):
        return name[:-17]
    if name.endswith(".txt"):
        return name[:-4]
    return Path(name).stem


def extension_kind(name):
    if name.endswith(".visible_text.txt"):
        return ".visible_text.txt"
    return "".join(Path(name).suffixes[-1:])


def format_variant(a, b):
    an, bn = Path(a).name, Path(b).name
    astem, bstem = strip_visible_text_suffix(an), strip_visible_text_suffix(bn)
    if astem != bstem:
        return False
    exts = {extension_kind(an), extension_kind(bn)}
    return exts in ({".html", ".txt"}, {".html", ".visible_text.txt"}, {".pdf", ".txt"})


def chunk_base(name):
    stem = Path(name).stem
    return CHUNK_RE.sub("_", stem).strip("_-")


def chunk_pair(a, b):
    an, bn = Path(a).name, Path(b).name
    return CHUNK_RE.search(Path(an).stem) and CHUNK_RE.search(Path(bn).stem) and chunk_base(an) == chunk_base(bn)


def read_doc_text(abs_path):
    if not abs_path.exists():
        return ""
    suffixes = "".join(abs_path.suffixes).lower()
    try:
        if suffixes.endswith(".html") or suffixes.endswith(".htm"):
            raw = abs_path.read_text(encoding="utf-8", errors="ignore")
            return BeautifulSoup(raw, "html.parser").get_text("\n")
        if suffixes.endswith(".txt") or suffixes.endswith(".xml") or suffixes.endswith(".csv"):
            return abs_path.read_text(encoding="utf-8", errors="ignore")
        if suffixes.endswith(".pdf"):
            cache_dir = Path("/tmp/ofac_sanctions_pdf_text_cache")
            cache_dir.mkdir(parents=True, exist_ok=True)
            key = hashlib.md5(str(abs_path).encode("utf-8")).hexdigest()
            cache = cache_dir / f"{key}.txt"
            if not cache.exists():
                subprocess.run(
                    ["pdftotext", "-layout", str(abs_path), str(cache)],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                )
            if cache.exists():
                return cache.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""
    return ""


TEXT_CACHE = {}


def text_for_doc(rel):
    rel = str(rel)
    if rel not in TEXT_CACHE:
        TEXT_CACHE[rel] = read_doc_text(doc_abs(rel))
    return TEXT_CACHE[rel]


def doc_dir(rel):
    return str(Path(rel).parent)


def build_boilerplate(dirs):
    by_dir = {}
    for d in sorted(dirs):
        abs_dir = OUT / d if d.startswith("documents/") else ROOT / d
        files = [p for p in abs_dir.iterdir() if p.is_file() and not p.name.startswith("_")]
        docs = []
        for p in files:
            rel = str(p.relative_to(OUT)) if str(p).startswith(str(OUT)) else str(p.relative_to(ROOT))
            txt = text_for_doc(rel)
            lines = {norm_line(x) for x in txt.splitlines()}
            lines = {x for x in lines if len(x.split()) >= 3}
            toks = norm_tokens(txt)
            docs.append((lines, shingles(toks)))
        n = len(docs)
        line_counts, sh_counts = Counter(), Counter()
        for lines, sh in docs:
            line_counts.update(lines)
            sh_counts.update(sh)
        threshold = n * 0.30
        by_dir[d] = {
            "lines": {x for x, c in line_counts.items() if c > threshold},
            "shingles": {x for x, c in sh_counts.items() if c > threshold},
        }
    return by_dir


RESID_CACHE = {}


def residual_shingles(rel, boilerplate):
    if rel in RESID_CACHE:
        return RESID_CACHE[rel]
    txt = text_for_doc(rel)
    bp = boilerplate.get(doc_dir(rel), {"lines": set(), "shingles": set()})
    kept_lines = []
    for line in txt.splitlines():
        nl = norm_line(line)
        if nl and nl in bp["lines"]:
            continue
        kept_lines.append(line)
    toks = norm_tokens("\n".join(kept_lines))
    sh = shingles(toks) - bp["shingles"]
    RESID_CACHE[rel] = sh
    return sh


def jaccard(a, b):
    if not a and not b:
        return 0.0
    return len(a & b) / max(1, len(a | b))


def update_dcmi(row, dcmi):
    row["dcmi_relation"] = dcmi
    if "dcmi" in row:
        row["dcmi"] = dcmi


def path_tokens_without_version(path):
    stem = Path(path).stem.lower()
    toks = re.split(r"[^a-z0-9]+", stem)
    kept = []
    for t in toks:
        if not t:
            continue
        if DATE_RE.fullmatch(t):
            continue
        if re.fullmatch(r"\d+[a-z]?", t):
            continue
        kept.append(t)
    return kept


def version_values(path, evidence=""):
    s = f"{Path(path).stem} {evidence}".lower()
    vals = []
    for m in DATE_RE.finditer(s):
        digits = re.sub(r"\D", "", m.group(0))
        vals.append(("date", int(digits)))
    for m in re.finditer(r"\bgl[-_\s]*(\d+)([a-z]?)\b", s):
        vals.append(("gl", int(m.group(1)) * 100 + (ord(m.group(2)) - 96 if m.group(2) else 0)))
    for m in re.finditer(r"\b(\d{1,4})([a-z])?\b", s):
        vals.append(("num", int(m.group(1)) * 100 + (ord(m.group(2)) - 96 if m.group(2) else 0)))
    return vals


def series_edge_kept(row):
    a, b = row.get("a", ""), row.get("b", "")
    if Path(a).parent != Path(b).parent:
        return False
    at, bt = path_tokens_without_version(a), path_tokens_without_version(b)
    if not at or at != bt:
        return False
    av, bv = version_values(a, row.get("evidence", "")), version_values(b, row.get("evidence", ""))
    for ak, ax in av:
        for bk, bx in bv:
            if ak == bk and ax < bx:
                return True
    return False


def build_manifest_url_map():
    url_to_doc = {}
    for mf in DOCS.glob("**/_manifest.jsonl"):
        base = mf.parent
        for row in read_jsonl(mf):
            candidates = []
            if row.get("path"):
                candidates.append(ROOT / row["path"])
            for ext in (".html", ".pdf", ".xml", ".txt"):
                if row.get("slice_key"):
                    candidates.append(base / f"{row['slice_key']}{ext}")
                if row.get("md5"):
                    candidates.append(base / f"{row['md5']}{ext}")
            real = next((p for p in candidates if p.exists()), None)
            if not real:
                continue
            rel = str(real.relative_to(OUT)) if str(real).startswith(str(OUT)) else str(real.relative_to(ROOT))
            for key in ("url", "primary_url"):
                if row.get(key):
                    url_to_doc[row[key].rstrip("/")] = rel
    return url_to_doc


def extract_resolved_url(evidence):
    m = re.search(r"resolved=([^;]+)", evidence or "")
    return m.group(1).strip().rstrip("/") if m else ""


def reference_kept(row, url_map):
    b = row.get("b", "")
    if not b.startswith("documents/") or not doc_abs(b).exists():
        return False
    resolved = extract_resolved_url(row.get("evidence", ""))
    if not resolved:
        return True
    mapped = url_map.get(resolved)
    return mapped in (None, b)


def parse_col(ref):
    table, col = ref.rsplit(".", 1)
    return table, col


def col_values(con, ref, limit=20000):
    table, col = parse_col(ref)
    q = f'SELECT "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL LIMIT {limit}'
    vals = []
    for (v,) in con.execute(q).fetchall():
        s = str(v).strip()
        if s:
            vals.append(s.lower())
    return vals


def generic_column(col, semantic_type):
    c = col.lower()
    if semantic_type in GENERIC_SEMANTIC_TYPES:
        return True
    if c in GENERIC_COLS:
        return True
    toks = [t for t in re.split(r"[^a-z0-9]+", c) if t]
    return bool(toks) and all(t in GENERIC_COLS for t in toks)


def schema_match_kept(con, row):
    if row.get("relation") != "SCHEMA_MATCH":
        return True
    semantic_type = row.get("semantic_type") or ""
    lt, lc = parse_col(row["left"])
    rt, rc = parse_col(row["right"])
    if generic_column(lc, semantic_type) or generic_column(rc, semantic_type):
        return False
    left_vals, right_vals = col_values(con, row["left"]), col_values(con, row["right"])
    if not left_vals or not right_vals:
        return False
    lset, rset = set(left_vals), set(right_vals)
    inter = len(lset & rset)
    overlap_coeff = inter / max(1, min(len(lset), len(rset)))
    j = inter / max(1, len(lset | rset))
    declared = float(row.get("value_overlap") or 0.0)
    if overlap_coeff >= 0.30 or j >= 0.10 or declared >= 0.30:
        return True
    if len(lset) <= 25 and len(rset) <= 25:
        return abs(len(lset) - len(rset)) / max(len(lset), len(rset), 1) <= 0.20
    return False


def field_hit(value, body_tokens, body_text):
    toks = [t for t in norm_tokens(str(value)) if len(t) > 1]
    if not toks:
        return None
    phrase = " ".join(toks)
    if len(toks) >= 2 and phrase in body_text:
        return True
    return (sum(1 for t in toks if t in body_tokens) / len(toks)) >= 0.50


def row_corroborated(row, doc_rel):
    txt = text_for_doc(doc_rel)
    body_text = " ".join(norm_tokens(txt))
    body_tokens = set(body_text.split())
    preferred = []
    fallback = []
    for k, v in row.items():
        if v is None:
            continue
        s = str(v).strip()
        if not s or s.lower() in {"nan", "none"}:
            continue
        kl = k.lower()
        if any(x in kl for x in ("title", "name", "question", "answer", "remarks")):
            preferred.append(s)
        elif any(x in kl for x in ("gl_id", "eo_number", "program_code", "cfr_part")):
            fallback.append(s)
    values = preferred or fallback
    hits = [field_hit(v, body_tokens, body_text) for v in values]
    hits = [h for h in hits if h is not None]
    return bool(hits) and (sum(1 for h in hits if h) / len(hits)) >= 0.50


def docdata_candidates(con):
    candidates = []
    def output_rel(path_value):
        s = str(path_value).strip()
        if not s or s.lower() in {"nan", "none", "."}:
            return None
        p = Path(s)
        try:
            return str(p.relative_to("output")) if p.parts and p.parts[0] == "output" else str(p)
        except ValueError:
            return str(p)

    for row in con.execute("SELECT * FROM dim_general_license WHERE pdf_path IS NOT NULL").fetchdf().to_dict("records"):
        rel = output_rel(row.get("pdf_path"))
        if rel:
            candidates.append((row, rel))
    eo_rows = con.execute(
        """
        SELECT b.eo_number, b.program_code, d.eo_title, d.signing_president,
               d.federal_register_citation, d.pdf_path
        FROM bridge_eo_program b
        JOIN dim_executive_order d USING (eo_number)
        WHERE d.pdf_path IS NOT NULL
        """
    ).fetchdf().to_dict("records")
    for row in eo_rows:
        rel = output_rel(row.get("pdf_path"))
        if rel:
            candidates.append((row, rel))
    return [(r, p) for r, p in candidates if doc_abs(p).exists()]


def main():
    docdoc = list(read_jsonl(DOCDOC_IN))
    semantic = list(read_jsonl(SEM_IN))
    docdata = list(read_jsonl(DOCDATA_IN))
    near_types = {"DUPLICATE", "FUZZY"}
    near_edges = [r for r in docdoc if r.get("type") in near_types]
    dirs = {doc_dir(r["a"]) for r in near_edges} | {doc_dir(r["b"]) for r in near_edges}
    boilerplate = build_boilerplate(dirs)
    url_map = build_manifest_url_map()

    near_counts = {
        "in": len(near_edges),
        "format_variant": 0,
        "chunk_to_series": 0,
        "boilerplate_dropped": 0,
        "true_near_dup_kept": 0,
    }
    clean_docdoc = []
    series_in = 0
    series_kept = 0
    all_refs = []
    for row in docdoc:
        row = dict(row)
        typ = row.get("type")
        if typ in near_types:
            a, b = row.get("a", ""), row.get("b", "")
            if format_variant(a, b):
                row["type"] = "FORMAT_VARIANT"
                update_dcmi(row, "dcterms:hasFormat")
                near_counts["format_variant"] += 1
                clean_docdoc.append(row)
            elif chunk_pair(a, b):
                row["type"] = "SERIES_PART"
                update_dcmi(row, "dcterms:isPartOf")
                near_counts["chunk_to_series"] += 1
                clean_docdoc.append(row)
            else:
                sim = jaccard(residual_shingles(a, boilerplate), residual_shingles(b, boilerplate))
                row["evidence"] = (row.get("evidence", "") + f"; residual_non_boilerplate_5shingle_jaccard={sim:.3f}").strip("; ")
                if sim >= 0.85:
                    row["type"] = "NEAR_DUP"
                    update_dcmi(row, "dcterms:hasFormat")
                    near_counts["true_near_dup_kept"] += 1
                    clean_docdoc.append(row)
                else:
                    near_counts["boilerplate_dropped"] += 1
            continue
        if typ in {"SERIES", "VERSION_CHAIN", "SERIES_PART"}:
            series_in += 1
            if series_edge_kept(row):
                series_kept += 1
                clean_docdoc.append(row)
            continue
        if typ == "REFERENCES":
            all_refs.append(row)
            if reference_kept(row, url_map):
                clean_docdoc.append(row)
            continue
        clean_docdoc.append(row)

    con = duckdb.connect(str(DB), read_only=True)
    schema_in = sum(1 for r in semantic if r.get("relation") == "SCHEMA_MATCH")
    clean_semantic = []
    schema_kept = 0
    for row in semantic:
        keep = schema_match_kept(con, row)
        if keep:
            clean_semantic.append(row)
            if row.get("relation") == "SCHEMA_MATCH":
                schema_kept += 1

    rng = random.Random(20260708)
    candidates = docdata_candidates(con)
    sample_n = min(150, len(candidates))
    sample = rng.sample(candidates, sample_n) if sample_n else []
    corroborated = sum(1 for row, doc in sample if row_corroborated(row, doc))
    corroboration_rate = round(corroborated / sample_n, 4) if sample_n else 0.0

    ref_sample_n = min(100, len(all_refs))
    ref_sample = rng.sample(all_refs, ref_sample_n) if ref_sample_n else []
    refs_resolved = sum(1 for r in ref_sample if reference_kept(r, url_map))

    write_jsonl(DOCDOC_CLEAN, clean_docdoc)
    write_jsonl(SEM_CLEAN, clean_semantic)
    report = {
        "scenario": "ofac_sanctions",
        "near_dup": near_counts,
        "recheck": {
            "docdata_sampled": sample_n,
            "docdata_corroborated_rate": corroboration_rate,
            "schema_match_in": schema_in,
            "schema_match_kept": schema_kept,
            "series_in": series_in,
            "series_kept": series_kept,
            "references_sampled": ref_sample_n,
            "references_resolved": refs_resolved,
        },
        "clean_docdoc_edges": len(clean_docdoc),
        "clean_semantic_edges": len(clean_semantic),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
