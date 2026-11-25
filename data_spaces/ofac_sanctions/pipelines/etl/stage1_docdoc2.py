#!/usr/bin/env python3
import collections
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
from itertools import combinations
from urllib.parse import urljoin, urldefrag, urlparse, urlunparse

from bs4 import BeautifulSoup


SCENARIO = "ofac_sanctions"
ROOT = "/data/DataScenarios/ofac_sanctions"
OUT = os.path.join(ROOT, "output")
DOCS = os.path.join(OUT, "documents")
AUDIT = os.path.join(OUT, "audit")

DOC_EXTS = {".html", ".htm", ".pdf", ".txt", ".md", ".xml", ".json", ".jsonl", ".zip"}
STOP_HTML = ("script", "style", "noscript", "header", "footer", "nav")


def rel(path):
    return os.path.relpath(path, OUT)


def md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_url(url, base=None):
    if not url:
        return ""
    url = url.strip()
    if base:
        url = urljoin(base, url)
    url, _frag = urldefrag(url)
    p = urlparse(url)
    if p.scheme and p.scheme not in ("http", "https"):
        return ""
    host = p.netloc.lower()
    path = re.sub(r"/+$", "", p.path or "/")
    return urlunparse((p.scheme.lower(), host, path, "", p.query, ""))


def norm_url_noquery(url, base=None):
    u = norm_url(url, base)
    p = urlparse(u)
    return urlunparse((p.scheme, p.netloc, p.path, "", "", ""))


def doc_files():
    files = []
    for dirpath, _dirs, names in os.walk(DOCS):
        for name in names:
            if name in {"_manifest.jsonl", "_manifest.json", "manifest_failures.jsonl"} or name.endswith(".meta.json"):
                continue
            path = os.path.join(dirpath, name)
            ext = os.path.splitext(name)[1].lower()
            if ext in DOC_EXTS:
                files.append(path)
    return sorted(files)


def load_jsonl(path):
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except OSError:
        pass
    return rows


def canonical_from_html(path):
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""
    soup = BeautifulSoup(text, "html.parser")
    node = soup.find("link", rel=lambda v: v and "canonical" in v)
    return norm_url(node.get("href")) if node else ""


def manifest_bindings(files, md5_to_files):
    file_set = set(files)
    url_to_file = {}
    meta = {f: {} for f in files}
    by_base = {os.path.basename(f).lower(): f for f in files}

    for path in files:
        if path.lower().endswith((".html", ".htm")):
            u = canonical_from_html(path)
            if u:
                url_to_file[u] = path
                url_to_file[norm_url_noquery(u)] = path
                meta[path]["canonical_url"] = u

    for dirpath, _dirs, names in os.walk(DOCS):
        if "_manifest.jsonl" not in names:
            continue
        mpath = os.path.join(dirpath, "_manifest.jsonl")
        for row in load_jsonl(mpath):
            if row.get("status") not in (None, "ok", "wayback"):
                continue
            candidates = []
            if row.get("path"):
                p = row["path"]
                candidates.append(os.path.join(ROOT, p) if p.startswith("output/") else os.path.join(OUT, p))
            sk = str(row.get("slice_key") or "")
            if sk:
                names = [
                    f"{sk}.html",
                    f"{sk}.pdf",
                    f"{sk}.xml",
                    f"{sk}.zip",
                    f"{sk.upper()}.pdf",
                    f"{sk.replace('gl_', '')}.pdf",
                    f"{sk.replace('eo_', '').replace('_pdf', '').upper()}.pdf",
                    f"case_{sk.replace('pdf_', '')}.pdf",
                ]
                for name in names:
                    candidates.append(os.path.join(dirpath, name))
                    if name.lower() in by_base:
                        candidates.append(by_base[name.lower()])
            if row.get("md5"):
                candidates.extend(md5_to_files.get(str(row["md5"]).lower(), []))

            target = next((p for p in candidates if p in file_set), None)
            if not target:
                continue
            meta[target].update({k: row[k] for k in ("source_id", "slice_key", "url", "primary_url", "retrieved_at") if k in row})
            for key in ("url", "primary_url"):
                if row.get(key):
                    u = norm_url(row[key])
                    url_to_file[u] = target
                    url_to_file[norm_url_noquery(row[key])] = target
    return meta, url_to_file


def edge(a, b, typ, dcmi, iana, strength, assertion, method, evidence, needs_human=False):
    if a == b:
        return None
    return {
        "edge_kind": "doc<->doc",
        "a": rel(a),
        "b": rel(b),
        "type": typ,
        "dcmi_relation": dcmi,
        "iana_relation": iana,
        "strength": strength,
        "assertion": assertion,
        "method": method,
        "evidence": evidence,
        "needs_human": bool(needs_human),
    }


def add_edge(edges, seen, *args, unordered=False, **kwargs):
    e = edge(*args, **kwargs)
    if not e:
        return
    pair = tuple(sorted((e["a"], e["b"]))) if unordered else (e["a"], e["b"])
    key = (e["type"], e["method"].split(";", 1)[0], pair)
    if key in seen:
        return
    seen.add(key)
    edges.append(e)


def semantic_pair_exists(edges, typ, a, b, method_prefix=None):
    pair = tuple(sorted((rel(a), rel(b))))
    for e in edges:
        if e.get("type") != typ:
            continue
        if tuple(sorted((e.get("a"), e.get("b")))) != pair:
            continue
        if method_prefix is None or e.get("method", "").startswith(method_prefix):
            return True
    return False


def import_existing_register(edges, seen, rel_to_abs):
    path = os.path.join(AUDIT, "dependency_register_docdoc.jsonl")
    if not os.path.exists(path):
        return
    exact_duplicate_pairs = set()
    for row in load_jsonl(path):
        if not isinstance(row, dict):
            continue
        a = row.get("a")
        b = row.get("b")
        if a not in rel_to_abs or b not in rel_to_abs:
            continue
        typ = row.get("type")
        method = row.get("method", "imported_register")
        pair = tuple(sorted((a, b))) if typ in {"DUPLICATE", "FUZZY"} else (a, b)
        if typ == "DUPLICATE" and method.startswith("byte_"):
            if pair in exact_duplicate_pairs:
                continue
            exact_duplicate_pairs.add(pair)
        key = (typ, method.split(";", 1)[0], pair)
        if key in seen:
            continue
        seen.add(key)
        edges.append({
            "edge_kind": "doc<->doc",
            "a": a,
            "b": b,
            "type": typ,
            "dcmi_relation": row.get("dcmi_relation", row.get("dcmi", "dcterms:relation")),
            "iana_relation": row.get("iana_relation", row.get("iana", "related")),
            "strength": row.get("strength", "low"),
            "assertion": row.get("assertion", "inferred"),
            "method": method,
            "evidence": row.get("evidence", "imported from existing dependency_register_docdoc.jsonl"),
            "needs_human": bool(row.get("needs_human", False)),
        })


def clean_html(path, keep_links=False):
    raw = open(path, encoding="utf-8", errors="replace").read()
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup.find_all(STOP_HTML):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    if keep_links:
        return soup, root
    return re.sub(r"\s+", " ", root.get_text(" ", strip=True)).lower()


def pdf_text(path):
    try:
        proc = subprocess.run(
            ["pdftotext", "-q", "-enc", "UTF-8", path, "-"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        text = proc.stdout.decode("utf-8", "replace")
    except Exception:
        text = ""
    if len(text.strip()) < 80:
        try:
            import pypdf

            reader = pypdf.PdfReader(path)
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:20])
        except Exception:
            text = ""
    return re.sub(r"\s+", " ", text).lower()


def text_for(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in (".html", ".htm"):
            return clean_html(path)
        if ext == ".pdf":
            return pdf_text(path)
        if ext in (".txt", ".md", ".xml", ".json", ".jsonl"):
            return re.sub(r"\s+", " ", open(path, encoding="utf-8", errors="replace").read()).lower()
    except OSError:
        return ""
    return ""


def shingles(text, k=7):
    toks = re.findall(r"[a-z0-9]+", text)
    if len(toks) < k:
        return set(toks)
    return {" ".join(toks[i : i + k]) for i in range(len(toks) - k + 1)}


def gl_version_key(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    m = re.match(r"^(?:(?P<program>[A-Z]+)-)?GL-(?P<num>\d+)(?P<suffix>[A-Z](?:-\d+)?)?$", stem, re.I)
    if not m:
        return None
    suffix = (m.group("suffix") or "").upper()
    program = (m.group("program") or "GLOBAL").upper()
    return (program, int(m.group("num"))), suffix


def suffix_rank(suffix):
    if not suffix:
        return 0
    rank = 0
    for ch in re.findall(r"[A-Z]", suffix.upper()):
        rank = rank * 26 + (ord(ch) - 64)
    tail = re.search(r"-(\d+)$", suffix)
    return rank * 100 + (int(tail.group(1)) if tail else 0)


def order_key(meta, path):
    vals = [os.path.basename(path), meta.get(path, {}).get("url", ""), meta.get(path, {}).get("slice_key", "")]
    text = " ".join(v for v in vals if v)
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", text) or re.search(r"(20\d{2})[-_](\d{2})[-_](\d{2})", text)
    if m:
        return "".join(m.groups())
    m = re.search(r"(20\d{2})[-_](\d{2})", text)
    if m:
        return "".join(m.groups()) + "00"
    m = re.search(r"\b(20\d{2})\b", text)
    if m:
        return m.group(1) + "0000"
    g = gl_version_key(path)
    if g:
        return f"GL{g[0][0]}{g[0][1]:05d}{suffix_rank(g[1]):04d}"
    m = re.search(r"EO(\d+)", os.path.basename(path), re.I)
    if m:
        return f"EO{int(m.group(1)):06d}"
    return os.path.basename(path).lower()


def fuzzy_name(path):
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    stem = re.sub(r"\b(case|pdf|raw|download|inline)\b", " ", stem)
    stem = re.sub(r"[_\-]+", " ", stem)
    return re.sub(r"\s+", " ", stem).strip()


def main():
    os.makedirs(AUDIT, exist_ok=True)
    files = doc_files()
    sizes = {}
    md5_to_files = collections.defaultdict(list)
    for path in files:
        sizes[path] = os.path.getsize(path)
        h = md5_file(path)
        md5_to_files[h].append(path)
        md5_to_files[h[:16]].append(path)

    meta, url_to_file = manifest_bindings(files, md5_to_files)
    edges = []
    seen = set()
    rel_to_abs = {rel(path): path for path in files}
    import_existing_register(edges, seen, rel_to_abs)

    for h, group in sorted(md5_to_files.items()):
        if len(h) != 32:
            continue
        uniq = sorted(set(group))
        if len(uniq) < 2:
            continue
        for a, b in combinations(uniq, 2):
            if semantic_pair_exists(edges, "DUPLICATE", a, b, "byte_"):
                continue
            add_edge(edges, seen, a, b, "DUPLICATE", "dcterms:hasFormat", "duplicate", "high", "inferred", "byte_md5_exact", f"md5={h}; byte_size={sizes[a]}", unordered=True)

    by_gl = collections.defaultdict(list)
    for path in files:
        g = gl_version_key(path)
        if g:
            by_gl[g[0]].append((suffix_rank(g[1]), g[1], path))
    for key, group in sorted(by_gl.items()):
        suffixes = {s for _r, s, _p in group}
        if len(group) > 1 and len(suffixes) > 1:
            group = sorted(group)
            for (_r1, s1, a), (_r2, s2, b) in zip(group, group[1:]):
                add_edge(edges, seen, a, b, "VERSION_CHAIN", "dcterms:isVersionOf", "successor-version", "high", "inferred", "filename_gl_version_token", f"logical_gl={key[0]}-GL-{key[1]}; version_token {s1 or 'base'} -> {s2 or 'base'}")

    by_series = collections.defaultdict(list)
    for path in files:
        if os.path.basename(path) in ("_manifest.jsonl", "manifest_failures.jsonl"):
            continue
        sid = meta.get(path, {}).get("source_id")
        if not sid:
            parts = rel(path).split(os.sep)
            sid = parts[2] if len(parts) > 2 else os.path.basename(os.path.dirname(path))
        by_series[sid].append(path)
    for sid, group in sorted(by_series.items()):
        if len(group) < 2:
            continue
        group = sorted(group, key=lambda p: order_key(meta, p))
        for a, b in zip(group, group[1:]):
            add_edge(edges, seen, a, b, "SERIES", "dcterms:isPartOf", "collection", "medium", "inferred", "manifest_source_id_adjacent_chain", f"source_id={sid}; order_key {order_key(meta, a)} -> {order_key(meta, b)}")

    for path in files:
        if not path.lower().endswith((".html", ".htm")):
            continue
        base = meta.get(path, {}).get("canonical_url") or meta.get(path, {}).get("url") or "https://ofac.treasury.gov/"
        try:
            _soup, root = clean_html(path, keep_links=True)
        except OSError:
            continue
        for node in root.find_all("a", href=True):
            href = node.get("href", "").strip()
            if href.startswith(("#", "mailto:", "tel:", "javascript:")):
                continue
            u = norm_url(href, base)
            target = url_to_file.get(u) or url_to_file.get(norm_url_noquery(href, base))
            if not target or target == path:
                continue
            label = re.sub(r"\s+", " ", node.get_text(" ", strip=True))[:120]
            add_edge(edges, seen, path, target, "REFERENCES", "dcterms:references", "related", "high", "explicit", "html_a_href_url_resolved", f"href={href}; resolved={u}; anchor={label}")

    existing_pairs = {tuple(sorted((e["a"], e["b"]))) for e in edges if e["type"] in ("DUPLICATE", "VERSION_CHAIN")}
    texts = {}
    sh = {}
    for path in files:
        text = text_for(path)
        if len(text) >= 300:
            texts[path] = text
            sh[path] = shingles(text)

    by_bucket = collections.defaultdict(list)
    for path in sh:
        ext = os.path.splitext(path)[1].lower()
        sid = meta.get(path, {}).get("source_id") or rel(path).split(os.sep)[1]
        bucket = int(round(sizes[path] / 50000.0))
        for b in (bucket - 1, bucket, bucket + 1):
            by_bucket[(ext, sid, b)].append(path)
    tested = set()
    for group in by_bucket.values():
        for a, b in combinations(sorted(set(group)), 2):
            pkey = tuple(sorted((rel(a), rel(b))))
            if pkey in tested or pkey in existing_pairs:
                continue
            tested.add(pkey)
            if not sh[a] or not sh[b]:
                continue
            jac = len(sh[a] & sh[b]) / len(sh[a] | sh[b])
            if jac >= 0.85:
                add_edge(edges, seen, a, b, "DUPLICATE", "dcterms:hasFormat", "duplicate", "high", "inferred", "near_dup_jaccard_7shingle", f"jaccard={jac:.3f}; shingles={len(sh[a])},{len(sh[b])}", unordered=True)

    for sid, group in sorted(by_series.items()):
        group = [p for p in group if p in texts and os.path.basename(p) not in ("_manifest.jsonl", "manifest_failures.jsonl")]
        if len(group) < 2:
            continue
        local_seen = set()
        for a, b in combinations(sorted(group, key=fuzzy_name), 2):
            pkey = tuple(sorted((rel(a), rel(b))))
            if pkey in local_seen or pkey in existing_pairs:
                continue
            local_seen.add(pkey)
            na, nb = fuzzy_name(a), fuzzy_name(b)
            if not na or not nb:
                continue
            name_score = difflib.SequenceMatcher(None, na, nb).ratio()
            if name_score < 0.86:
                continue
            size_ratio = min(sizes[a], sizes[b]) / max(sizes[a], sizes[b]) if max(sizes[a], sizes[b]) else 0
            score = 0.75 * name_score + 0.25 * size_ratio
            if score >= 0.82:
                add_edge(edges, seen, a, b, "FUZZY", "dcterms:relation", "related", "low", "inferred", "fellegi_sunter_filename_size", f"source_id={sid}; name_similarity={name_score:.3f}; size_ratio={size_ratio:.3f}; probability_score={score:.3f}", needs_human=True, unordered=True)

    edges = sorted(edges, key=lambda e: (e["type"], e["a"], e["b"], e["method"]))
    reg_path = os.path.join(AUDIT, "dependency_register_docdoc.jsonl")
    with open(reg_path, "w", encoding="utf-8") as f:
        for e in edges:
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")

    counts = {
        "duplicate": sum(1 for e in edges if e["type"] == "DUPLICATE" and e["method"] == "byte_md5_exact"),
        "near_dup": sum(1 for e in edges if e["type"] == "DUPLICATE" and e["method"].startswith("near_dup")),
        "version_chain": sum(1 for e in edges if e["type"] == "VERSION_CHAIN"),
        "series": sum(1 for e in edges if e["type"] == "SERIES"),
        "references": sum(1 for e in edges if e["type"] == "REFERENCES"),
        "fuzzy_needs_human": sum(1 for e in edges if e["type"] == "FUZZY" and e["needs_human"]),
    }
    summary = {"scenario": SCENARIO, "total_docs": len(files), "counts": counts, "total_edges": len(edges)}
    sum_path = os.path.join(AUDIT, "stage1_docdoc2_ofac_sanctions.json")
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(reg_path)
    print(sum_path)


if __name__ == "__main__":
    sys.exit(main())
