#!/usr/bin/env python3
import csv
import json
import re
from collections import Counter, defaultdict, deque
from pathlib import Path
from urllib.parse import unquote, urlparse

import duckdb


ROOT = Path("/data/DataScenarios/us_aviation_ops")
AUDIT = ROOT / "output" / "audit"
DB = ROOT / "output" / "sqlite" / "us_aviation_ops.duckdb"
CROSSWALK_DIR = ROOT / "output" / "datasets" / "crosswalks"

US_STATES = [
    ("AL", "01", "Alabama"), ("AK", "02", "Alaska"), ("AZ", "04", "Arizona"),
    ("AR", "05", "Arkansas"), ("CA", "06", "California"), ("CO", "08", "Colorado"),
    ("CT", "09", "Connecticut"), ("DE", "10", "Delaware"), ("DC", "11", "District of Columbia"),
    ("FL", "12", "Florida"), ("GA", "13", "Georgia"), ("HI", "15", "Hawaii"),
    ("ID", "16", "Idaho"), ("IL", "17", "Illinois"), ("IN", "18", "Indiana"),
    ("IA", "19", "Iowa"), ("KS", "20", "Kansas"), ("KY", "21", "Kentucky"),
    ("LA", "22", "Louisiana"), ("ME", "23", "Maine"), ("MD", "24", "Maryland"),
    ("MA", "25", "Massachusetts"), ("MI", "26", "Michigan"), ("MN", "27", "Minnesota"),
    ("MS", "28", "Mississippi"), ("MO", "29", "Missouri"), ("MT", "30", "Montana"),
    ("NE", "31", "Nebraska"), ("NV", "32", "Nevada"), ("NH", "33", "New Hampshire"),
    ("NJ", "34", "New Jersey"), ("NM", "35", "New Mexico"), ("NY", "36", "New York"),
    ("NC", "37", "North Carolina"), ("ND", "38", "North Dakota"), ("OH", "39", "Ohio"),
    ("OK", "40", "Oklahoma"), ("OR", "41", "Oregon"), ("PA", "42", "Pennsylvania"),
    ("RI", "44", "Rhode Island"), ("SC", "45", "South Carolina"), ("SD", "46", "South Dakota"),
    ("TN", "47", "Tennessee"), ("TX", "48", "Texas"), ("UT", "49", "Utah"),
    ("VT", "50", "Vermont"), ("VA", "51", "Virginia"), ("WA", "53", "Washington"),
    ("WV", "54", "West Virginia"), ("WI", "55", "Wisconsin"), ("WY", "56", "Wyoming"),
    ("AS", "60", "American Samoa"), ("GU", "66", "Guam"), ("MP", "69", "Northern Mariana Islands"),
    ("PR", "72", "Puerto Rico"), ("VI", "78", "Virgin Islands"),
]


def load_jsonl(path):
    rows = []
    with path.open() as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def parse_ref(ref):
    table, col = ref.split(".", 1)
    return table, col


def qident(name):
    return '"' + name.replace('"', '""') + '"'


def norm_label(text):
    text = unquote(str(text or ""))
    text = re.sub(r"\.[A-Za-z0-9]+$", "", text)
    text = re.sub(r"[_%+\-]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def label_from_url(url):
    if not url:
        return ""
    parsed = urlparse(url)
    part = Path(parsed.path).name or Path(parsed.path).parent.name
    return norm_label(part)


def label_from_path(path):
    return norm_label(Path(path).stem)


def evidence_label(evidence, key):
    m = re.search(rf"{re.escape(key)}=([^;]+)", evidence or "")
    return norm_label(m.group(1)) if m else ""


def build_manifest_index():
    idx = {}
    for mp in (ROOT / "output" / "documents").rglob("_manifest.jsonl"):
        for row in load_jsonl(mp):
            p = row.get("path")
            if p:
                idx[p] = row
    return idx


def doc_summary(path, manifest, evidence="", side="a"):
    meta = manifest.get(path, {})
    label = evidence_label(evidence, f"label_{side}") or label_from_url(meta.get("source_url")) or label_from_path(path)
    year = meta.get("year") or ""
    collection = "/".join(Path(path).parts[2:4]) if path.startswith("output/documents/") else Path(path).parent.name
    bits = [f"{collection} 文档"]
    if year:
        bits.append(f"{year} 年快照")
    if label:
        bits.append(f"主题/标题线索为 {label}")
    return "；".join(bits) + "。"


def column_summary(ref):
    table, col = parse_ref(ref)
    return f"{table}.{col} 数据列；语义上标注为候选关联键或同类字段。"


def score_from_evidence(evidence):
    m = re.search(r"score=([0-9.]+)", evidence or "")
    return float(m.group(1)) if m else None


def create_crosswalk_tables(con):
    con.execute("CREATE SCHEMA IF NOT EXISTS main")
    con.execute(
        """
        CREATE OR REPLACE TABLE xw_airport_codes AS
        WITH raw AS (
        SELECT
          upper(nullif(trim(airport_iata), '')) AS airport_iata,
          upper(nullif(trim(airport_icao), '')) AS airport_icao,
          upper(nullif(trim(location_identifier), '')) AS faa_location_identifier,
          airport_name,
          'dim_airport' AS source_basis
        FROM dim_airport
        WHERE nullif(trim(airport_iata), '') IS NOT NULL
           OR nullif(trim(airport_icao), '') IS NOT NULL
        UNION ALL
        SELECT
          upper(nullif(trim(airport_iata), '')) AS airport_iata,
          upper(nullif(trim(airport_icao), '')) AS airport_icao,
          upper(nullif(trim(airport_icao), '')) AS faa_location_identifier,
          station_name AS airport_name,
          'dim_weather_station' AS source_basis
        FROM dim_weather_station
        WHERE nullif(trim(airport_iata), '') IS NOT NULL
           OR nullif(trim(airport_icao), '') IS NOT NULL
        )
        SELECT airport_iata, airport_icao, faa_location_identifier,
               any_value(airport_name) AS airport_name,
               string_agg(DISTINCT source_basis, ';') AS source_basis
        FROM raw
        GROUP BY 1, 2, 3
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE xw_airline_codes AS
        SELECT DISTINCT
          upper(nullif(trim(unique_carrier), '')) AS bts_unique_carrier,
          upper(nullif(trim(iata_carrier_code), '')) AS iata_carrier_code,
          upper(nullif(trim(icao_carrier_code), '')) AS icao_carrier_code,
          carrier_name,
          'dim_carrier' AS source_basis
        FROM dim_carrier
        WHERE nullif(trim(unique_carrier), '') IS NOT NULL
           OR nullif(trim(iata_carrier_code), '') IS NOT NULL
           OR nullif(trim(icao_carrier_code), '') IS NOT NULL
        """
    )
    con.execute("DROP TABLE IF EXISTS xw_us_state_codes")
    con.execute(
        """
        CREATE TABLE xw_us_state_codes(
          state_abbr VARCHAR,
          state_fips VARCHAR,
          state_name VARCHAR,
          source_basis VARCHAR
        )
        """
    )
    con.executemany(
        "INSERT INTO xw_us_state_codes VALUES (?, ?, ?, ?)",
        [(a, f, n, "US Census ANSI/FIPS state code list") for a, f, n in US_STATES],
    )
    CROSSWALK_DIR.mkdir(parents=True, exist_ok=True)
    for table in ["xw_airport_codes", "xw_airline_codes", "xw_us_state_codes"]:
        out = CROSSWALK_DIR / f"{table}.csv"
        con.execute(f"COPY (SELECT * FROM {table} ORDER BY 1, 2, 3) TO {str(out)!r} (HEADER, DELIMITER ',')")


def semantic_kind(ref, semantic_type):
    st = semantic_type or ""
    col = ref.split(".", 1)[1]
    if col in {"Origin", "Dest", "Div1Airport", "airport_iata"}:
        return "airport_iata"
    if col == "airport_icao":
        return "airport_icao"
    if col == "location_identifier":
        return "faa_location_identifier"
    if col == "icao_carrier_code":
        return "icao_carrier_code"
    if col in {"Reporting_Airline", "IATA_CODE_Reporting_Airline", "iata_carrier_code", "unique_carrier"}:
        return "iata_carrier_code"
    if col.endswith("StateFips"):
        return "state_fips"
    if col.endswith("StateName"):
        return "state_name"
    if col.endswith("State"):
        return "state_abbr"
    if "airport_iata" in st:
        return "airport_iata"
    if "airport_icao" in st:
        return "airport_icao"
    if "faa_location_identifier" in st:
        return "faa_location_identifier"
    if "airline_icao_code" in st:
        return "icao_carrier_code"
    if "airline_carrier_code" in st:
        return "iata_carrier_code"
    if "fips_state" in st:
        return "state_fips"
    if "us_state_name" in st:
        return "state_name"
    if "us_state" in st:
        return "state_abbr"
    return None


def crosswalk_for(k1, k2):
    if {k1, k2} <= {"airport_iata", "airport_icao", "faa_location_identifier"}:
        return "xw_airport_codes"
    if {k1, k2} <= {"iata_carrier_code", "icao_carrier_code"}:
        return "xw_airline_codes"
    if {k1, k2} <= {"state_abbr", "state_fips", "state_name"}:
        return "xw_us_state_codes"
    return None


_VALUE_CACHE = {}


def get_values(con, table, col):
    key = (table, col)
    if key in _VALUE_CACHE:
        return _VALUE_CACHE[key]
    rows = con.execute(
        f"""
        SELECT upper(nullif(trim(CAST({qident(col)} AS VARCHAR)), '')) AS v, count(*) AS n
        FROM {qident(table)}
        WHERE nullif(trim(CAST({qident(col)} AS VARCHAR)), '') IS NOT NULL
        GROUP BY 1
        """
    ).fetchall()
    _VALUE_CACHE[key] = rows
    return rows


def precompute_value_cache(con, sem_rows):
    needed = {
        parse_ref(row[side])
        for row in sem_rows
        if row.get("relation") == "CROSSWALK_JOIN"
        for side in ("left", "right")
    }
    for table, col in sorted(needed):
        if table == "flight_event_bts_ontime":
            print(f"  distinct sample {table}.{col}", flush=True)
            get_values(con, table, col)


def mapped_value_set(con, xw_table, from_kind, to_kind):
    return dict(
        con.execute(
            f"""
            SELECT DISTINCT upper(CAST({qident(from_kind)} AS VARCHAR)) AS child_value,
                            upper(CAST({qident(to_kind)} AS VARCHAR)) AS parent_value
            FROM {xw_table}
            WHERE {qident(from_kind)} IS NOT NULL AND {qident(to_kind)} IS NOT NULL
            """
        ).fetchall()
    )


def measure_crosswalks(con, sem_rows):
    results = []
    for row in [r for r in sem_rows if r.get("relation") == "CROSSWALK_JOIN"]:
        parent_ref = row["left"]
        child_ref = row["right"]
        parent_table, parent_col = parse_ref(parent_ref)
        child_table, child_col = parse_ref(child_ref)
        left_kind = semantic_kind(parent_ref, row.get("semantic_type"))
        right_kind = semantic_kind(child_ref, row.get("semantic_type"))
        xw_table = crosswalk_for(left_kind, right_kind)
        child_counts = get_values(con, child_table, child_col)
        parent_values = {v for v, _ in get_values(con, parent_table, parent_col)}
        mapped = mapped_value_set(con, xw_table, right_kind, left_kind) if xw_table else {}
        denom = sum(n for v, n in child_counts if v is not None)
        covered = sum(n for v, n in child_counts if mapped.get(v) in parent_values)
        coverage = covered / denom if denom else 0.0
        distinct_denom = len([1 for v, n in child_counts if v is not None])
        distinct_covered = len([1 for v, n in child_counts if mapped.get(v) in parent_values])
        decision = "KEEP" if coverage >= 0.9 else "DROPPED_PARTIAL"
        if decision == "KEEP":
            reason = "coverage >= 0.9"
        elif coverage == 0:
            reason = "mapping yields no parent-coded values in parent column; likely false semantic match or empty population"
        elif coverage < 0.9 and "airport" in (xw_table or ""):
            reason = "hub/snapshot airport dimension covers a narrower airport universe than the child fact/diversion column"
        else:
            reason = "different population or incomplete mapping coverage"
        card = {
            "edge": [parent_ref, child_ref],
            "coverage": round(coverage, 6),
            "decision": decision,
            "xw_table": xw_table,
            "cardinality": "M:N" if parent_table == child_table else "M:1",
            "child_nonnull_rows": int(denom),
            "child_distinct": distinct_denom,
            "child_distinct_covered": distinct_covered,
            "reason": reason,
        }
        results.append(card)
    return results


GENERIC_TOKENS = {
    "year", "month", "date", "id", "uuid", "name", "title", "code", "type",
    "status", "count", "total", "url", "description"
}


def schema_prune(sem_rows):
    kept = []
    pruned = []
    for row in [r for r in sem_rows if r.get("relation") == "SCHEMA_MATCH"]:
        cols = [row["left"].split(".", 1)[1].lower(), row["right"].split(".", 1)[1].lower()]
        st = (row.get("semantic_type") or "").lower()
        generic = any(tok in st.split("_") or tok in c for tok in GENERIC_TOKENS for c in cols)
        if generic:
            pruned.append({**row, "prune_reason": "generic identifier/name/code-style schema match"})
            continue
        if row.get("value_overlap", 0) >= 0.9 and row.get("semantic_type"):
            kept.append(row)
        else:
            pruned.append({**row, "prune_reason": "value distribution or semantic type not strong enough"})
    return kept, pruned


def series_prune(doc_rows):
    series = [r for r in doc_rows if r.get("type") == "SERIES"]
    kept_edges = []
    pruned = []
    for row in series:
        method = row.get("method")
        evidence = row.get("evidence", "")
        if method in {"date_series_token", "manifest_same_source_url_snapshots"}:
            kept_edges.append(row)
        else:
            pruned.append({**row, "prune_reason": "no true date series or version-token shared stem"})
    graph = defaultdict(set)
    for row in kept_edges:
        graph[row["a"]].add(row["b"])
        graph[row["b"]].add(row["a"])
    seen = set()
    groups = []
    for node in sorted(graph):
        if node in seen:
            continue
        q = deque([node])
        seen.add(node)
        members = []
        while q:
            cur = q.popleft()
            members.append(cur)
            for nxt in graph[cur]:
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        methods = sorted({r.get("method") for r in kept_edges if r["a"] in members and r["b"] in members})
        groups.append({"members": sorted(members), "methods": methods, "size": len(members)})
    return groups, pruned


def make_review_cards(sem_rows, doc_rows, crosswalk_results, schema_pruned, series_pruned):
    manifest = build_manifest_index()
    cards = []
    seen = set()

    def add(card):
        key = json.dumps(card, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            cards.append(card)

    for row in sem_rows:
        if row.get("relation") == "SAME_SEMANTIC_TYPE" and row.get("needs_human"):
            add({
                "pair": [row["left"], row["right"]],
                "A_summary": column_summary(row["left"]),
                "B_summary": column_summary(row["right"]),
                "why_related": row.get("evidence", ""),
                "where_related": f"字段 {row['left']} 与 {row['right']}；semantic_type={row.get('semantic_type')}",
                "impact_if_wrong": "若误判为依赖，会把描述性/治理字段当作可 join 键，污染建模依赖。",
                "suggested": "uncertain",
            })

    for row in doc_rows:
        if row.get("type") == "FUZZY" and row.get("needs_human"):
            evidence = row.get("evidence", "")
            score = score_from_evidence(evidence)
            suggested = "related" if score is not None and score >= 0.70 else "uncertain"
            add({
                "pair": [row["a"], row["b"]],
                "A_summary": doc_summary(row["a"], manifest, evidence, "a"),
                "B_summary": doc_summary(row["b"], manifest, evidence, "b"),
                "why_related": "低置信 fuzzy slug 相似：" + evidence,
                "where_related": "文件名/URL slug token 与 sequence_ratio/token_jaccard 证据。",
                "impact_if_wrong": "主要影响文档相关性图；通常不应自动生成数据 join，但会影响检索和上下文聚合。",
                "suggested": suggested,
            })

    for r in crosswalk_results:
        if r["decision"] == "DROPPED_PARTIAL":
            add({
                "pair": r["edge"],
                "A_summary": column_summary(r["edge"][0]),
                "B_summary": column_summary(r["edge"][1]),
                "why_related": f"语义上需要 {r['xw_table']} 转码，但实测 child 行覆盖率只有 {r['coverage']:.3f}。",
                "where_related": f"crosswalk={r['xw_table']}；child_nonnull_rows={r['child_nonnull_rows']}；covered_distinct={r['child_distinct_covered']}/{r['child_distinct']}",
                "impact_if_wrong": "若误保留，会把大量 unmapped/NULL child 行当作有效依赖，导致错 join 或系统性漏数。",
                "suggested": "not_related" if r["coverage"] < 0.5 else "uncertain",
            })

    for row in schema_pruned:
        add({
            "pair": [row["left"], row["right"]],
            "A_summary": column_summary(row["left"]),
            "B_summary": column_summary(row["right"]),
            "why_related": row.get("evidence", ""),
            "where_related": f"SCHEMA_MATCH 被剪枝；semantic_type={row.get('semantic_type')}；value_overlap={row.get('value_overlap')}",
            "impact_if_wrong": "若误保留，通用 ID/name/code 字段会制造无业务含义的表内依赖。",
            "suggested": "not_related",
        })

    for row in series_pruned:
        if row.get("method") == "manifest_source_id":
            add({
                "pair": [row["a"], row["b"]],
                "A_summary": doc_summary(row["a"], manifest, row.get("evidence", ""), "a"),
                "B_summary": doc_summary(row["b"], manifest, row.get("evidence", ""), "b"),
                "why_related": row.get("evidence", ""),
                "where_related": "仅共享 source_id/目录，没有日期序列或版本 token 共享 stem。",
                "impact_if_wrong": "若误保留，会把同一资料包内不同方法文档误作版本序列。",
                "suggested": "not_related",
            })
    return cards


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    sem_rows = load_jsonl(AUDIT / "dependency_register_semantic.jsonl")
    doc_rows = load_jsonl(AUDIT / "dependency_register_docdoc.jsonl")
    con = duckdb.connect(str(DB))
    con.execute("PRAGMA threads=4")
    print("building crosswalk tables", flush=True)
    create_crosswalk_tables(con)
    print("precomputing fact distinct values", flush=True)
    precompute_value_cache(con, sem_rows)
    print("measuring crosswalk coverage", flush=True)
    crosswalk_results = measure_crosswalks(con, sem_rows)
    print("pruning schema/doc series and writing review cards", flush=True)
    schema_kept, schema_pruned = schema_prune(sem_rows)
    series_groups, series_pruned = series_prune(doc_rows)
    cards = make_review_cards(sem_rows, doc_rows, crosswalk_results, schema_pruned, series_pruned)
    audit = {
        "scenario": "us_aviation_ops",
        "crosswalk": {
            "kept": sum(1 for r in crosswalk_results if r["decision"] == "KEEP"),
            "dropped_partial": sum(1 for r in crosswalk_results if r["decision"] == "DROPPED_PARTIAL"),
            "xw_tables_built": 3,
            "examples": [
                {"edge": r["edge"], "coverage": r["coverage"], "decision": r["decision"]}
                for r in crosswalk_results[:10]
            ],
        },
        "prune": {
            "schema_match_kept": len(schema_kept),
            "schema_match_pruned": len(schema_pruned),
            "series_kept_groups": len(series_groups),
            "series_pruned": len(series_pruned),
        },
        "review_cards": len(cards),
    }
    detail = {
        "crosswalk_results": crosswalk_results,
        "schema_match_kept": schema_kept,
        "schema_match_pruned": schema_pruned,
        "series_groups": series_groups,
        "series_pruned": series_pruned,
    }
    write_json(AUDIT / "stage1_land_us_aviation_ops.json", audit)
    write_json(AUDIT / "stage1_review_cards_us_aviation_ops.json", cards)
    write_json(AUDIT / "stage1_land_us_aviation_ops.detail.json", detail)
    print(json.dumps(audit, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
