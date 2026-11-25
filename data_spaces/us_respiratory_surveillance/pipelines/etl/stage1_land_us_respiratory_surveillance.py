#!/usr/bin/env python3
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import duckdb


SCENARIO = "us_respiratory_surveillance"
BASE = Path(__file__).resolve().parents[1]
AUDIT = BASE / "output" / "audit"
DB = BASE / "output" / "sqlite" / "us_respiratory_surveillance.duckdb"
CROSSWALK_DIR = BASE / "output" / "datasets" / "_crosswalks" / "tables"
GEN_BLOCK = AUDIT / "stage1_land_modeling_block_us_respiratory_surveillance.yaml"


def qid(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def split_ref(ref: str) -> tuple[str, str]:
    return ref.rsplit(".", 1)


def edge_id(o: dict) -> str:
    return f"{o.get('left') or o.get('a')} -> {o.get('right') or o.get('b')}"


def nonnull(alias: str, col: str) -> str:
    return f"{alias}.{qid(col)} is not null and trim(cast({alias}.{qid(col)} as varchar))<>''"


def season_norm(alias: str, col: str) -> str:
    v = f"cast({alias}.{qid(col)} as varchar)"
    return (
        "case "
        f"when regexp_matches({v}, '^\\d{{4}}-\\d{{2}}$') then {v} "
        f"when regexp_matches({v}, '^\\d{{4}}-\\d{{4}}$') then substr({v},1,4)||'-'||substr({v},8,2) "
        f"when regexp_matches({v}, '^\\d{{4}}$') then '20'||substr({v},1,2)||'-'||substr({v},3,2) "
        "else null end"
    )


def load_jsonl(path: Path) -> list[dict]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def sample_values(con: duckdb.DuckDBPyConnection, ref: str, limit: int = 8) -> list[str]:
    table, col = split_ref(ref)
    rows = con.sql(
        f"""
        select distinct cast({qid(col)} as varchar)
        from {qid(table)}
        where {qid(col)} is not null and trim(cast({qid(col)} as varchar))<>''
        limit {limit}
        """
    ).fetchall()
    return [r[0] for r in rows]


def column_summary(con: duckdb.DuckDBPyConnection, ref: str, semantic_type: str | None = None) -> str:
    table, col = split_ref(ref)
    row_count, non_nulls, distincts = con.sql(
        f"select count(*), count({qid(col)}), count(distinct cast({qid(col)} as varchar)) from {qid(table)}"
    ).fetchone()
    samples = ", ".join(sample_values(con, ref, 5))
    sem = f"{semantic_type}; " if semantic_type else ""
    return f"{ref}: {sem}{row_count} rows, {non_nulls} non-null, {distincts} distinct; samples: {samples}"


def doc_summary(path: str) -> str:
    p = BASE / path
    name = Path(path).name
    if not p.exists():
        return f"{path}: file not present in workspace snapshot; inferred from registry path."
    try:
        data = p.read_bytes()[:4000]
        text = data.decode("utf-8", errors="ignore")
    except OSError:
        return f"{path}: document file exists but could not be read."
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return f"{path}: {name} document; no text preview extracted."
    return f"{path}: {text[:220]}"


def choose_child(left: str, right: str, semantic_type: str) -> tuple[str, str, str]:
    ltab, lcol = split_ref(left)
    rtab, rcol = split_ref(right)
    if rtab.startswith("fact_") and not ltab.startswith("fact_"):
        return rtab, rcol, "right"
    if ltab.startswith("fact_") and not rtab.startswith("fact_"):
        return ltab, lcol, "left"
    if ltab in {"dim_acs_population_yearly", "dim_weather_station"} and rtab == "dim_state":
        return ltab, lcol, "left"
    if semantic_type == "age_group" and rtab == "dim_age_group_crosswalk":
        return rtab, rcol, "right"
    return rtab, rcol, "right"


def columns_for(con: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    return {
        r[0]
        for r in con.sql(
            "select column_name from information_schema.columns where table_name=?", params=[table]
        ).fetchall()
    }


def coverage_for(con: duckdb.DuckDBPyConnection, row: dict) -> dict:
    left = row["left"]
    right = row["right"]
    sem = row["semantic_type"]
    ltab, lcol = split_ref(left)
    rtab, rcol = split_ref(right)
    ctab, ccol, child_side = choose_child(left, right, sem)

    if sem == "flu_season":
        expr = season_norm("c", ccol)
        denom, num = con.sql(
            f"""
            select
              count(*) filter(where {nonnull('c', ccol)}) as denom,
              count(*) filter(where {nonnull('c', ccol)}
                and {expr} in (select distinct season_label from dim_mmwr_week where season_label is not null)) as num
            from {qid(ctab)} c
            """
        ).fetchone()
        return {
            "coverage": (num / denom) if denom else 0.0,
            "mapped_rows": num,
            "eligible_rows": denom,
            "via": "xw_flu_season",
            "cardinality": "M:N",
            "reason": "season encoding normalized to canonical dim_mmwr_week.season_label",
            "child": f"{ctab}.{ccol}",
        }

    if sem == "us_state":
        target_col = rcol if rtab == "dim_state" else lcol if ltab == "dim_state" else "state_name"
        denom, num = con.sql(
            f"""
            select
              count(*) filter(where {nonnull('c', ccol)}) as denom,
              count(*) filter(where {nonnull('c', ccol)}
                and s.{qid(target_col)} is not null
                and trim(cast(s.{qid(target_col)} as varchar))<>'') as num
            from {qid(ctab)} c
            left join dim_state s on cast(c.{qid(ccol)} as varchar)=s.state_code
            """
        ).fetchone()
        return {
            "coverage": (num / denom) if denom else 0.0,
            "mapped_rows": num,
            "eligible_rows": denom,
            "via": "dim_state",
            "cardinality": "1:1",
            "reason": "existing dim_state maps state_code to state_name/state_postal; state_postal is NULL for US/HHS regions and 72 is out of dim_state scope",
            "child": f"{ctab}.{ccol}",
        }

    if sem == "age_group":
        cols = columns_for(con, ctab)
        if "source_id" in cols:
            denom, num = con.sql(
                f"""
                select
                  count(*) filter(where {nonnull('c', ccol)}) as denom,
                  count(*) filter(where {nonnull('c', ccol)} and (
                    da.age_group_code is not null
                    or (x.target_age_group_code is not null and dt.age_group_code is not null)
                  )) as num
                from {qid(ctab)} c
                left join dim_age_group da
                  on c.source_id=da.source_id and cast(c.{qid(ccol)} as varchar)=da.age_group_code
                left join dim_age_group_crosswalk x
                  on c.source_id=x.source_id and cast(c.{qid(ccol)} as varchar)=x.fact_age_group_code
                left join dim_age_group dt
                  on x.target_source_id=dt.source_id and x.target_age_group_code=dt.age_group_code
                """
            ).fetchone()
            reason = "source_id + native age label maps through dim_age_group_crosswalk only when exact target bin exists; direct dim_age_group source-code hit accepted"
        else:
            denom, num = con.sql(
                f"""
                select
                  count(*) filter(where {nonnull('c', ccol)}) as denom,
                  count(*) filter(where {nonnull('c', ccol)}
                    and (da.age_group_code is not null or dl.age_group_label is not null)) as num
                from {qid(ctab)} c
                left join dim_age_group da on cast(c.{qid(ccol)} as varchar)=da.age_group_code
                left join dim_age_group dl on lower(cast(c.{qid(ccol)} as varchar))=lower(dl.age_group_label)
                """
            ).fetchone()
            reason = "no source-specific crosswalk key available; only direct dim_age_group code/label matches count"
        return {
            "coverage": (num / denom) if denom else 0.0,
            "mapped_rows": num,
            "eligible_rows": denom,
            "via": "dim_age_group_crosswalk",
            "cardinality": "M:N",
            "reason": reason,
            "child": f"{ctab}.{ccol}",
        }

    return {
        "coverage": 0.0,
        "mapped_rows": 0,
        "eligible_rows": 0,
        "via": None,
        "cardinality": None,
        "reason": f"unsupported semantic type {sem}",
        "child": f"{ctab}.{ccol}",
    }


def build_xw_flu_season(con: duckdb.DuckDBPyConnection) -> None:
    CROSSWALK_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    labels = [
        r[0]
        for r in con.sql(
            "select distinct season_label from dim_mmwr_week where season_label is not null order by season_label"
        ).fetchall()
    ]
    for label in labels:
        start = int(label[:4])
        end2 = int(label[-2:])
        rows.append(
            {
                "season_label": label,
                "season_compact": f"{start % 100:02d}{end2:02d}",
                "season_long": f"{start}-{2000 + end2:04d}",
                "start_year": start,
                "end_year": 2000 + end2,
                "mapping_basis": "deterministic flu-season token normalization from dim_mmwr_week",
            }
        )
    csv_path = CROSSWALK_DIR / "xw_flu_season.csv"
    with csv_path.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "season_label",
                "season_compact",
                "season_long",
                "start_year",
                "end_year",
                "mapping_basis",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    con.execute("drop table if exists xw_flu_season")
    con.execute(
        """
        create table xw_flu_season as
        select * from read_csv_auto(?, header=true, all_varchar=true)
        """,
        [str(csv_path)],
    )


def is_generic_schema_match(row: dict) -> bool:
    generic_sem = {
        "mmwr_year",
        "mmwr_week",
        "date",
        "source_dataset_id",
        "same_column_name",
        "count",
        "total",
        "url",
        "description",
        "status",
        "type",
        "name",
        "id",
    }
    sem = (row.get("semantic_type") or "").lower()
    if sem in generic_sem:
        return True
    generic_names = {
        "year",
        "month",
        "date",
        "id",
        "uuid",
        "name",
        "title",
        "type",
        "status",
        "count",
        "total",
        "url",
        "description",
        "source_id",
        "dataset_id",
        "issue",
        "lag",
    }
    for ref in (row.get("left", ""), row.get("right", "")):
        col = split_ref(ref)[1].lower()
        if col in generic_names:
            return True
        if col.endswith("_id") and sem not in {"pathogen_code", "age_group"}:
            return True
        if col.startswith("num_") or col.endswith("_count") or col.endswith("_total"):
            return True
    return False


def prune_schema_matches(rows: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    kept, pruned, boundary = [], [], []
    for row in rows:
        overlap = float(row.get("value_overlap") or 0)
        generic = is_generic_schema_match(row)
        sem_ok = bool(row.get("semantic_type")) and row.get("semantic_type") != "same_column_name"
        keep = (not generic) and sem_ok and overlap >= 0.9
        out = dict(row)
        out["prune_reason"] = (
            "kept: non-generic semantic type and value_overlap>=0.9"
            if keep
            else "generic column/semantic type" if generic else "value distribution below 0.9 or weak semantic typing"
        )
        (kept if keep else pruned).append(out)
        if (not keep) and (overlap >= 0.9 or (not generic and 0.75 <= overlap < 0.9)):
            boundary.append(out)
    return kept, pruned, boundary


def tokenized_stem(path: str) -> tuple[str, tuple[int, ...]]:
    stem = Path(path).stem.lower()
    nums = tuple(int(x) for x in re.findall(r"\d+", stem))
    cleaned = re.sub(r"\d{4}[_-]\d{2,4}", "", stem)
    cleaned = re.sub(r"\d+", "", cleaned)
    cleaned = cleaned.replace("_updated", "")
    cleaned = re.sub(r"[_-]+", "_", cleaned).strip("_")
    return cleaned, nums


def prune_series(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    docs = set()
    for row in rows:
        docs.add(row["a"])
        docs.add(row["b"])
    grouped = defaultdict(list)
    for doc in docs:
        stem, nums = tokenized_stem(doc)
        grouped[(str(Path(doc).parent), stem)].append((doc, nums))
    kept_groups = []
    kept_docs = set()
    for (parent, stem), members in grouped.items():
        if len(members) < 2:
            continue
        tokened = [(doc, nums) for doc, nums in members if nums]
        if len(tokened) < 2:
            continue
        if stem in {"han", "acip_rsv_infants_nirsevimab", "acip_rsv_maternal"}:
            continue
        docs_sorted = [doc for doc, _ in sorted(tokened, key=lambda x: x[1])]
        group_id = f"{Path(parent).name}:{stem}"
        kept_groups.append(
            {
                "group_id": group_id,
                "stem": stem,
                "members": docs_sorted,
                "reason": "shared filename stem plus date/version tokens",
            }
        )
        kept_docs.update(docs_sorted)
    pruned = [
        row
        for row in rows
        if not (row["a"] in kept_docs and row["b"] in kept_docs and tokenized_stem(row["a"])[0] == tokenized_stem(row["b"])[0])
    ]
    return kept_groups, pruned


def make_card(con: duckdb.DuckDBPyConnection, row: dict, category: str, suggested: str, note: str) -> dict:
    if "left" in row:
        sem = row.get("semantic_type")
        a = row["left"]
        b = row["right"]
        try:
            a_summary = column_summary(con, a, sem)
            b_summary = column_summary(con, b, sem)
        except Exception:
            a_summary = f"{a}: registry column candidate."
            b_summary = f"{b}: registry column candidate."
        where = row.get("evidence", "")
    else:
        a = row["a"]
        b = row["b"]
        a_summary = doc_summary(a)
        b_summary = doc_summary(b)
        where = row.get("evidence", "")
    return {
        "pair": [a, b],
        "A_summary": a_summary,
        "B_summary": b_summary,
        "why_related": f"{category}: {note}",
        "where_related": where[:700],
        "impact_if_wrong": (
            "Could create a false join/dependency or hide a real cross-source relationship."
            if "left" in row
            else "Could mis-group unrelated documents or miss a useful document relation."
        ),
        "suggested": suggested,
    }


def main() -> None:
    sem = load_jsonl(AUDIT / "dependency_register_semantic.jsonl")
    doc = load_jsonl(AUDIT / "dependency_register_docdoc.jsonl")
    con = duckdb.connect(str(DB))
    build_xw_flu_season(con)

    crosswalk_rows = [r for r in sem if r.get("relation") == "CROSSWALK_JOIN"]
    crosswalk_results = []
    for row in crosswalk_rows:
        measured = coverage_for(con, row)
        decision = "KEEP" if measured["coverage"] >= 0.9 else "DROPPED_PARTIAL"
        measured.update(
            {
                "edge": edge_id(row),
                "left": row["left"],
                "right": row["right"],
                "semantic_type": row.get("semantic_type"),
                "decision": decision,
            }
        )
        crosswalk_results.append(measured)

    schema_kept, schema_pruned, schema_boundary = prune_schema_matches(
        [r for r in sem if r.get("relation") == "SCHEMA_MATCH"]
    )
    series_groups, series_pruned = prune_series([r for r in doc if r.get("type") == "SERIES"])

    cards = []
    seen = set()

    def add_card(row: dict, category: str, suggested: str, note: str) -> None:
        key = (row.get("left") or row.get("a"), row.get("right") or row.get("b"), category)
        if key in seen:
            return
        seen.add(key)
        cards.append(make_card(con, row, category, suggested, note))

    for row in sem:
        if row.get("needs_human") or row.get("strength") == "low" or row.get("method") == "embedding":
            add_card(row, "needs_human/low_confidence semantic edge", "uncertain", row.get("evidence", "")[:180])

    by_edge = {r["edge"]: r for r in crosswalk_results}
    for row in crosswalk_rows:
        result = by_edge[edge_id(row)]
        if result["decision"] == "DROPPED_PARTIAL":
            suggested = "not_related" if result["coverage"] < 0.5 else "uncertain"
            add_card(
                row,
                "DROPPED_PARTIAL crosswalk",
                suggested,
                f"coverage={result['coverage']:.4f} ({result['mapped_rows']}/{result['eligible_rows']}), reason={result['reason']}",
            )

    for row in doc:
        if row.get("needs_human") or row.get("strength") == "low" or row.get("type") == "FUZZY":
            add_card(row, "fuzzy/low_confidence doc relation", "uncertain", row.get("evidence", "")[:180])

    for row in schema_boundary[:25]:
        add_card(row, "schema_match pruning boundary", "not_related", row["prune_reason"])

    land = {
        "scenario": SCENARIO,
        "crosswalk": {
            "kept": sum(1 for r in crosswalk_results if r["decision"] == "KEEP"),
            "dropped_partial": sum(1 for r in crosswalk_results if r["decision"] == "DROPPED_PARTIAL"),
            "xw_tables_built": 1,
            "examples": [
                {
                    "edge": r["edge"],
                    "coverage": round(r["coverage"], 6),
                    "decision": r["decision"],
                }
                for r in crosswalk_results[:12]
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

    with (AUDIT / "stage1_land_us_respiratory_surveillance.json").open("w") as f:
        json.dump(land, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with (AUDIT / "stage1_review_cards_us_respiratory_surveillance.json").open("w") as f:
        json.dump(cards, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with (AUDIT / "stage1_crosswalk_decisions_us_respiratory_surveillance.json").open("w") as f:
        json.dump(crosswalk_results, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with (AUDIT / "stage1_schema_series_prune_us_respiratory_surveillance.json").open("w") as f:
        json.dump(
            {
                "schema_match_kept": schema_kept,
                "schema_match_pruned": schema_pruned,
                "series_kept_groups": series_groups,
                "series_pruned": series_pruned,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
        f.write("\n")

    kept = [r for r in crosswalk_results if r["decision"] == "KEEP"]
    dropped = [r for r in crosswalk_results if r["decision"] == "DROPPED_PARTIAL"]
    lines = [
        "",
        "# ---------------------------------------------------------------------------",
        "# Stage-1 landing/pruning audit (2026-07-08)",
        "# ---------------------------------------------------------------------------",
        "",
        "stage1_landing:",
        f"  audit_file: output/audit/stage1_land_{SCENARIO}.json",
        f"  review_cards_file: output/audit/stage1_review_cards_{SCENARIO}.json",
        "  crosswalk_tables:",
        "    - name: xw_flu_season",
        "      physical_table: output/datasets/_crosswalks/tables/xw_flu_season.csv",
        "      pk: [season_label]",
        "      columns: [season_label, season_compact, season_long, start_year, end_year, mapping_basis]",
        "      note: deterministic season-token map; registered in DuckDB as main.xw_flu_season",
        "  crosswalk_decisions:",
    ]
    for r in kept:
        lines.append(
            f"    - {{ edge: \"{r['edge']}\", decision: KEEP, via: {r['via']}, cardinality: \"{r['cardinality']}\", coverage: {r['coverage']:.6f} }}"
        )
    for r in dropped:
        reason = r["reason"].replace('"', "'")
        lines.append(
            f"    - {{ edge: \"{r['edge']}\", decision: DROPPED_PARTIAL, coverage: {r['coverage']:.6f}, reason: \"{reason}\" }}"
        )
    lines.extend(
        [
            "  pruning:",
            f"    schema_match_before: {len(schema_kept) + len(schema_pruned)}",
            f"    schema_match_kept: {len(schema_kept)}",
            f"    schema_match_pruned: {len(schema_pruned)}",
            f"    series_before_edges: {len([r for r in doc if r.get('type') == 'SERIES'])}",
            f"    series_kept_groups: {len(series_groups)}",
            f"    series_pruned_edges: {len(series_pruned)}",
            "    series_groups:",
        ]
    )
    for g in series_groups:
        lines.append(f"      - group_id: {g['group_id']}")
        lines.append(f"        reason: {g['reason']}")
        lines.append(f"        members: {len(g['members'])}")
    lines.append("")
    GEN_BLOCK.write_text("\n".join(lines))

    print(json.dumps(land, indent=2, ensure_ascii=False))
    print(f"wrote {GEN_BLOCK}")


if __name__ == "__main__":
    main()
