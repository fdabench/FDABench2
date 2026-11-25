#!/usr/bin/env python3
import collections
import difflib
import hashlib
import itertools
import json
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup


SCENARIO = "us_agriculture_commodities"
ROOT = Path("/data/DataScenarios/us_agriculture_commodities")
OUTPUT = ROOT / "output"
DOCS = OUTPUT / "documents"
AUDIT = OUTPUT / "audit"
REGISTER = AUDIT / "dependency_register_docdoc.jsonl"
SUMMARY = AUDIT / "stage1_docdoc2_us_agriculture_commodities.json"

TEXT_EXTS = {".html", ".htm", ".txt", ".md", ".json", ".jsonl", ".csv", ".tsv"}
MANIFEST_NAMES = {"_manifest.jsonl", "manifest.json"}
GENERIC_SLUGS = {"index", "api", "about", "glossary"}
DATE_FULL = re.compile(r"(?:^|[_-])((?:19|20)\d{2})[_-]?(\d{2})[_-]?(\d{2})(?:$|[_-])")
DATE_YEAR = re.compile(r"(?:^|[_-])((?:19|20)\d{2})(?:$|[_-])")
WASDE_MMYY = re.compile(r"^wasde(?P<mm>0[1-9]|1[0-2])(?P<yy>\d{2})(?P<ver>v\d+)?$", re.I)
VERSION_RE = re.compile(
    r"(?P<sep>[_-]?)(?P<tok>"
    r"v\d+|r\d+|rev(?:ision)?[_-]?\d+|version[_-]?\d+|"
    r"correct(?:ed)?|final|revised|"
    r"\d+(?:st|nd|rd|th)|part[_-]?\d+|chapter[_-]?\d+"
    r")$",
    re.I,
)
TOKEN_RE = re.compile(r"[a-z0-9]+")


def rel(path: Path) -> str:
    return path.relative_to(OUTPUT).as_posix()


def is_doc(path: Path) -> bool:
    return path.is_file() and path.name not in MANIFEST_NAMES and not path.name.endswith(".meta.json")


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_stem(path: Path) -> str:
    return re.sub(r"[^a-z0-9]+", "_", path.stem.lower()).strip("_")


def html_text(path: Path) -> str:
    soup = BeautifulSoup(path.read_text("utf-8", errors="replace"), "html.parser")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    return soup.get_text(" ")


def binary_strings(path: Path) -> str:
    data = path.read_bytes()
    chunks = re.findall(rb"[A-Za-z0-9][A-Za-z0-9 _.,;:/()%&+\-]{3,}", data)
    return " ".join(c.decode("latin1", errors="ignore") for c in chunks)


def text_for_similarity(path: Path) -> str:
    ext = path.suffix.lower()
    try:
        if ext in {".html", ".htm"}:
            return html_text(path)
        if ext in TEXT_EXTS:
            return path.read_text("utf-8", errors="replace")
        return binary_strings(path)
    except Exception:
        return ""


def tokens(path: Path) -> list[str]:
    return TOKEN_RE.findall(text_for_similarity(path).lower())


def shingles(tok: list[str], k: int = 5) -> set[str]:
    if len(tok) < k:
        return set(tok)
    return {" ".join(tok[i : i + k]) for i in range(len(tok) - k + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def edge(a, b, typ, dcmi, iana, strength, assertion, method, evidence, needs_human=False):
    return {
        "edge_kind": "doc<->doc",
        "a": a,
        "b": b,
        "type": typ,
        "dcmi_relation": dcmi,
        "iana_relation": iana,
        "strength": strength,
        "assertion": assertion,
        "method": method,
        "evidence": evidence,
        "needs_human": needs_human,
    }


def load_manifest_metadata() -> dict[str, dict]:
    meta = {}
    for mf in sorted(DOCS.rglob("*")):
        if mf.name not in MANIFEST_NAMES:
            continue
        if mf.name == "_manifest.jsonl":
            for line in mf.read_text("utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                add_manifest_row(meta, row)
        elif mf.name == "manifest.json":
            try:
                obj = json.loads(mf.read_text("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            for row in obj.get("documents", []):
                row.setdefault("source_id", obj.get("source_id"))
                add_manifest_row(meta, row)
    return meta


def add_manifest_row(meta: dict[str, dict], row: dict):
    p = row.get("path")
    if not p:
        return
    p = p.replace("\\", "/")
    marker = "output/documents/"
    if marker in p:
        r = "documents/" + p.split(marker, 1)[1]
    elif p.startswith("documents/"):
        r = p
    else:
        return
    cur = meta.setdefault(r, {})
    for key in ("source_id", "slice_key", "slug", "url", "primary_url", "fetched_url", "sha16"):
        if row.get(key) and not cur.get(key):
            cur[key] = row[key]


def source_id_for(path: Path, meta: dict[str, dict]) -> str:
    r = rel(path)
    if meta.get(r, {}).get("source_id"):
        return meta[r]["source_id"]
    parts = r.split("/")
    return parts[2] if len(parts) >= 3 and parts[0] == "documents" else ""


def slug_for(path: Path, meta: dict[str, dict]) -> str:
    r = rel(path)
    return meta.get(r, {}).get("slug") or meta.get(r, {}).get("slice_key") or path.stem


def doc_url_keys(docs: list[Path], meta: dict[str, dict]) -> dict[str, str]:
    raw = collections.defaultdict(list)
    for r, m in meta.items():
        for k in ("url", "primary_url", "fetched_url"):
            if m.get(k):
                raw[m[k].split("#", 1)[0].split("?", 1)[0]].append(r)
    for p in docs:
        if p.suffix.lower() not in {".html", ".htm"}:
            continue
        try:
            soup = BeautifulSoup(p.read_text("utf-8", errors="replace"), "html.parser")
        except Exception:
            continue
        for tag in soup.find_all(["link", "meta"]):
            url = ""
            rels = tag.get("rel") or []
            if tag.name == "link" and "canonical" in [str(x).lower() for x in rels]:
                url = tag.get("href") or ""
            if tag.name == "meta" and str(tag.get("property", "")).lower() == "og:url":
                url = tag.get("content") or ""
            if url:
                raw[url.split("#", 1)[0].split("?", 1)[0]].append(rel(p))
    out = {}
    for url, vals in raw.items():
        vals = sorted(set(vals), key=preferred_reference_target)
        out[url] = vals[0]
    return out


def preferred_reference_target(r: str) -> tuple[int, str]:
    if "/schema/" in r:
        return (0, r)
    if "/notes/" in r:
        return (1, r)
    return (2, r)


def html_origins(docs: list[Path]) -> dict[str, str]:
    origins = {}
    for p in docs:
        if p.suffix.lower() not in {".html", ".htm"}:
            continue
        try:
            soup = BeautifulSoup(p.read_text("utf-8", errors="replace"), "html.parser")
        except Exception:
            continue
        tag = soup.find("link", rel=lambda val: val and "canonical" in [str(x).lower() for x in val])
        if not tag:
            continue
        href = tag.get("href") or ""
        parsed = urlparse(href)
        if parsed.scheme and parsed.netloc:
            origins[rel(p)] = f"{parsed.scheme}://{parsed.netloc}"
    return origins


def parent_score(path: Path) -> tuple[int, str]:
    r = rel(path).lower()
    name = path.name.lower()
    stem = path.stem.lower()
    score = 0
    if "/raw/" in r and ("landing" in stem or stem in {"index", "about"}):
        score += 60
    if "/schema/" in r and name in {"index.html", "index.htm", "api.html", "wasde-report.html"}:
        score += 55
    if "/notes/" in r and ("about" in stem or stem in {"index", "farm-sector-income-finances"}):
        score += 45
    if "landing" in stem:
        score += 35
    if stem in {"index", "api"}:
        score += 30
    if path.suffix.lower() in {".html", ".htm"}:
        score += 10
    return (-score, r)


def strip_version(stem: str) -> tuple[str, str]:
    m = VERSION_RE.search(stem)
    if not m:
        return stem, ""
    return stem[: m.start()].rstrip("_-"), m.group("tok").lower()


def date_key(path: Path) -> tuple[str, str]:
    stem = path.stem.lower()
    m = WASDE_MMYY.match(stem)
    if m:
        yyyy = 2000 + int(m.group("yy"))
        return "wasde_monthly", f"{yyyy:04d}-{m.group('mm')}"
    m = DATE_FULL.search(stem)
    if m:
        prefix = (stem[: m.start()] + stem[m.end() :]).strip("_-")
        return re.sub(r"[_-]+", "_", prefix), f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return "", ""


def discover():
    docs = sorted(p for p in DOCS.rglob("*") if is_doc(p))
    meta = load_manifest_metadata()
    edges = []
    exact_pairs = set()

    by_hash = collections.defaultdict(list)
    for p in docs:
        by_hash[md5_file(p)].append(p)
    for h, group in by_hash.items():
        if len(group) < 2:
            continue
        for x, y in itertools.combinations(sorted(group, key=rel), 2):
            pair = tuple(sorted((rel(x), rel(y))))
            exact_pairs.add(pair)
            edges.append(
                edge(
                    pair[0],
                    pair[1],
                    "DUPLICATE",
                    "dcterms:hasFormat",
                    "duplicate",
                    "high",
                    "inferred",
                    "byte_hash_md5",
                    f"same md5={h}; bytes={x.stat().st_size}",
                )
            )

    sh = {}
    for p in docs:
        tok = tokens(p)
        s = shingles(tok)
        if len(s) >= 30:
            sh[p] = s
    for x, y in itertools.combinations(sorted(sh, key=rel), 2):
        pair = tuple(sorted((rel(x), rel(y))))
        if pair in exact_pairs:
            continue
        sim = jaccard(sh[x], sh[y])
        if sim >= 0.85:
            edges.append(
                edge(
                    pair[0],
                    pair[1],
                    "DUPLICATE",
                    "dcterms:hasFormat",
                    "duplicate",
                    "high",
                    "inferred",
                    "near_duplicate_word_5shingle_jaccard",
                    f"word_5shingle_jaccard={sim:.3f}; shingles={len(sh[x])}/{len(sh[y])}",
                )
            )

    by_version_key = collections.defaultdict(list)
    for p in docs:
        key, tok = strip_version(p.stem.lower())
        if tok:
            by_version_key[(p.parent.as_posix(), key, p.suffix.lower())].append((p, tok))
            original = p.with_name(key + p.suffix.lower())
            if original.exists() and is_doc(original):
                by_version_key[(p.parent.as_posix(), key, p.suffix.lower())].append((original, "original"))
    for (_parent, key, _ext), vals in by_version_key.items():
        unique = {}
        for p, tok in vals:
            unique[rel(p)] = (p, tok)
        if len(unique) < 2:
            continue
        ordered = sorted(unique.values(), key=lambda pt: (pt[1] == "original", rel(pt[0])))
        successor = ordered[0]
        for predecessor in sorted(ordered[1:], key=lambda pt: rel(pt[0])):
            edges.append(
                edge(
                    rel(successor[0]),
                    rel(predecessor[0]),
                    "VERSION_CHAIN",
                    "dcterms:replaces",
                    "predecessor-version",
                    "high",
                    "inferred",
                    "filename_version_token",
                    f"normalized_stem={key}; successor_token={successor[1]}; predecessor_token={predecessor[1]}",
                )
            )

    by_source = collections.defaultdict(list)
    for p in docs:
        sid = source_id_for(p, meta)
        if sid:
            by_source[sid].append(p)
    for sid, group in sorted(by_source.items()):
        if len(group) < 2:
            continue
        parent = sorted(group, key=parent_score)[0]
        if -parent_score(parent)[0] < 45:
            continue
        for child in sorted(group, key=rel):
            if child == parent:
                continue
            evidence_bits = [f"source_id={sid}", f"parent_score={-parent_score(parent)[0]}"]
            dk, dv = date_key(child)
            if dk:
                evidence_bits.append(f"date_series={dk}:{dv}")
            if meta.get(rel(child), {}).get("slug") or meta.get(rel(child), {}).get("slice_key"):
                evidence_bits.append(f"slug={slug_for(child, meta)}")
            edges.append(
                edge(
                    rel(parent),
                    rel(child),
                    "SERIES",
                    "dcterms:hasPart",
                    "collection",
                    "medium",
                    "inferred",
                    "source_id_parent_child",
                    "; ".join(evidence_bits),
                )
            )

    by_date = collections.defaultdict(list)
    for p in docs:
        key, val = date_key(p)
        if key and val:
            by_date[(source_id_for(p, meta), key, p.suffix.lower())].append((val, p))
    for (sid, key, ext), vals in sorted(by_date.items()):
        if len(vals) < 2:
            continue
        vals = sorted(vals)
        for (d1, p1), (d2, p2) in zip(vals, vals[1:]):
            edges.append(
                edge(
                    rel(p1),
                    rel(p2),
                    "SERIES",
                    "dcterms:isPartOf",
                    "collection",
                    "medium",
                    "inferred",
                    "date_series_adjacent",
                    f"series_key={key}; source_id={sid}; ext={ext}; dates={d1}->{d2}",
                )
            )

    basename_map = collections.defaultdict(list)
    for p in docs:
        basename_map[p.name.lower()].append(rel(p))
    url_map = doc_url_keys(docs, meta)
    origins = html_origins(docs)
    for p in docs:
        if p.suffix.lower() not in {".html", ".htm"}:
            continue
        try:
            soup = BeautifulSoup(p.read_text("utf-8", errors="replace"), "html.parser")
        except Exception:
            continue
        for tag in soup.find_all("a", href=True):
            href = tag.get("href") or ""
            target = resolve_href(p, href, basename_map, url_map, origins)
            if target and target != rel(p):
                edges.append(
                    edge(
                        rel(p),
                        target,
                        "REFERENCES",
                        "dcterms:references",
                        "related",
                        "high",
                        "explicit",
                        "html_a_href_local_resolution",
                        f"href={href[:180]}",
                    )
                )

    existing_pairs = {tuple(sorted((e["a"], e["b"]))) for e in edges if e["type"] != "FUZZY"}
    names = {p: norm_stem(p) for p in docs}
    slugs = {p: re.sub(r"[_-]+", "_", slug_for(p, meta).lower()) for p in docs}
    for x, y in itertools.combinations(docs, 2):
        pair = tuple(sorted((rel(x), rel(y))))
        if pair in existing_pairs:
            continue
        sx, sy = slugs[x], slugs[y]
        nx, ny = names[x], names[y]
        if sx == sy and sx in GENERIC_SLUGS:
            continue
        name_sim = max(difflib.SequenceMatcher(None, sx, sy).ratio(), difflib.SequenceMatcher(None, nx, ny).ratio())
        toks_x, toks_y = set(TOKEN_RE.findall(sx + "_" + nx)), set(TOKEN_RE.findall(sy + "_" + ny))
        tok_sim = jaccard(toks_x, toks_y)
        same_source = source_id_for(x, meta) and source_id_for(x, meta) == source_id_for(y, meta)
        score = 0.70 * name_sim + 0.20 * tok_sim + (0.10 if same_source else 0.0)
        if 0.76 <= score < 0.96 and tok_sim >= 0.35:
            edges.append(
                edge(
                    pair[0],
                    pair[1],
                    "FUZZY",
                    "dcterms:relation",
                    "related",
                    "low",
                    "inferred",
                    "fellegi_sunter_filename_slug",
                    f"score={score:.3f}; name_sim={name_sim:.3f}; token_jaccard={tok_sim:.3f}; same_source={bool(same_source)}; slugs={sx}|{sy}",
                    True,
                )
            )

    deduped = []
    seen = set()
    for e in sorted(edges, key=lambda x: (x["type"], x["a"], x["b"], x["method"], x["evidence"])):
        key = (e["type"], e["a"], e["b"], e["method"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(e)
    return docs, deduped


def resolve_href(source: Path, href: str, basename_map: dict[str, list[str]], url_map: dict[str, str], origins: dict[str, str]) -> str:
    clean = unquote(href).split("#", 1)[0].split("?", 1)[0]
    if not clean or clean.startswith(("mailto:", "javascript:", "tel:")):
        return ""
    if clean.startswith("/") and rel(source) in origins:
        target_url = origins[rel(source)] + clean
        if target_url in url_map:
            return url_map[target_url]
    if clean in url_map:
        return url_map[clean]
    parsed = urlparse(clean)
    if parsed.scheme in {"http", "https"}:
        no_query = clean.split("#", 1)[0].split("?", 1)[0]
        if no_query in url_map:
            return url_map[no_query]
        bn = os.path.basename(parsed.path).lower()
        matches = basename_map.get(bn, [])
        return matches[0] if len(matches) == 1 else ""
    candidate = (source.parent / clean).resolve()
    try:
        candidate.relative_to(DOCS.resolve())
        if candidate.exists() and is_doc(candidate):
            return rel(candidate)
    except Exception:
        pass
    bn = os.path.basename(clean).lower()
    matches = basename_map.get(bn, [])
    if len(matches) == 1:
        return matches[0]
    return ""


def main():
    AUDIT.mkdir(parents=True, exist_ok=True)
    docs, edges = discover()
    with REGISTER.open("w", encoding="utf-8") as fh:
        for e in edges:
            fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")

    counts = {
        "duplicate": sum(1 for e in edges if e["type"] == "DUPLICATE" and e["method"] == "byte_hash_md5"),
        "near_dup": sum(1 for e in edges if e["type"] == "DUPLICATE" and e["method"].startswith("near_duplicate")),
        "version_chain": sum(1 for e in edges if e["type"] == "VERSION_CHAIN"),
        "series": sum(1 for e in edges if e["type"] == "SERIES"),
        "references": sum(1 for e in edges if e["type"] == "REFERENCES"),
        "fuzzy_needs_human": sum(1 for e in edges if e["type"] == "FUZZY" and e["needs_human"]),
    }
    summary = {
        "scenario": SCENARIO,
        "total_docs": len(docs),
        "counts": counts,
        "total_edges": len(edges),
    }
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
