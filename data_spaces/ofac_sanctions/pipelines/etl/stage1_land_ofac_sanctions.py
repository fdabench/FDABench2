#!/usr/bin/env python3
import csv
import html
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import pandas as pd


ROOT = Path("/data/DataScenarios/ofac_sanctions")
AUDIT = ROOT / "output" / "audit"
DB = ROOT / "output" / "sqlite" / "ofac_sanctions.duckdb"
REF_TABLE_DIR = ROOT / "output" / "datasets" / "reference" / "tables"
MODELING = ROOT / "modeling.yaml"

SEMANTIC_REGISTER = AUDIT / "dependency_register_semantic.jsonl"
DOCDOC_REGISTER = AUDIT / "dependency_register_docdoc.jsonl"

STAGE_AUDIT = AUDIT / "stage1_land_ofac_sanctions.json"
REVIEW_CARDS = AUDIT / "stage1_review_cards_ofac_sanctions.json"


PROGRAM_COLUMNS = [
    "bridge_cfr_part_program.program_code",
    "bridge_eo_program.program_code",
    "bridge_faq_program.program_code",
    "bridge_recent_action_program.program_code",
    "dim_general_license.program_code",
    "fact_consolidated_program_designation.program_code",
    "fact_eu_sanction_entity.regime",
    "fact_general_license_event.program_code",
    "fact_sdn_program_designation.program_code",
    "fact_uk_sanction_entity.regime",
    "fact_un_sanction_entity.un_list_type",
]

ENTITY_TYPE_COLUMNS = [
    "dim_entity.entity_type",
    "fact_consolidated_entity.entity_type",
    "fact_eu_sanction_entity.entity_type",
    "fact_sdn_entity.entity_type",
    "fact_uk_sanction_entity.entity_type",
    "fact_un_sanction_entity.entity_type",
]

COMMON_SEMANTIC_TYPES = {
    "data_source_identifier",
    "person_or_org_name",
    "date",
    "file_path",
    "text",
    "city",
    "postal_code",
    "state_province",
    "address_uid_identifier",
    "iso_country",
    "alias_uid_identifier",
    "url",
    "entity_type",
}

COMMON_NAME_TOKENS = {
    "year",
    "month",
    "date",
    "id",
    "uid",
    "uuid",
    "name",
    "title",
    "code",
    "type",
    "status",
    "count",
    "total",
    "url",
    "description",
    "source",
    "path",
    "remarks",
}


def read_jsonl(path):
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def split_col(ref):
    table, col = ref.rsplit(".", 1)
    return table, col


def norm_value(value):
    if value is None:
        return ""
    s = html.unescape(str(value)).strip()
    s = re.sub(r"\s+", " ", s)
    return s


def slug(value):
    s = norm_value(value).lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "blank"


def program_concept(value):
    s0 = norm_value(value)
    if not s0:
        return None, "blank"
    s = s0.lower()
    plain = re.sub(r"[^a-z0-9]+", " ", s).strip()

    non_program_fragments = [
        "basic information",
        "ofac licenses",
        "compliance for",
        "how to",
        "web based activities",
        "personal communications",
        "list file formats",
        "financial institutions",
        "blocking and rejecting",
        "virtual currency",
        "50 rule",
        "filing reports",
        "credit report",
        "name matches",
        "receive notifications",
        "weak aliases",
        "starting an ofac compliance",
        "cross programmatic",
        "sdn list",
        "sanctions lists",
    ]
    if any(x in plain for x in non_program_fragments):
        return None, "faq_non_program_topic"

    rules = [
        ("russia_ukraine", ["russia", "ukraine", "peesa"]),
        ("iran", ["iran", " irn ", "ifca", "ifsr", "irgc", "caatsa iran", "561 related", "hrit ir"]),
        ("counter_terrorism", ["sdgt", "terror", "taqa", "al qaida", "daesh", "isil", "fto", "hizballah", "ham"]),
        ("north_korea", ["dprk", "north korea", " prk ", "korea"]),
        ("belarus", ["belarus", " blr "]),
        ("burma_myanmar", ["burma", "myanmar", " mmr "]),
        ("venezuela", ["venezuela", " ven "]),
        ("syria", ["syria", " syr ", "paarss", "hrit sy"]),
        ("cuba", ["cuba"]),
        ("cyber", ["cyber", " cyb "]),
        ("global_human_rights", ["glomag", "magnit", "human rights", "global anti corruption", " hrit "]),
        ("counter_narcotics", ["sdnt", "narc", "illicit drugs", " tco "]),
        ("nonproliferation", ["npwmd", "proliferation", "chemical weapons", " chem "]),
        ("iraq", ["iraq", " irq "]),
        ("libya", ["libya", " lby "]),
        ("somalia", ["somalia", " som "]),
        ("sudan", ["sudan", " sdnz ", "darfur"]),
        ("south_sudan", ["south sudan", "ssd"]),
        ("yemen", ["yemen", " yem "]),
        ("haiti", ["haiti", " hti "]),
        ("nicaragua", ["nicaragua", " nic "]),
        ("balkans", ["balkan", "bosnia"]),
        ("central_african_republic", ["central african", " car ", " caf "]),
        ("democratic_republic_congo", [" drc", "congo", " cod "]),
        ("mali", ["mali", " mli "]),
        ("guinea_bissau", ["guinea bissau", " gb "]),
        ("guinea", ["guinea", " gin "]),
        ("afghanistan_taliban", ["afghanistan", "taliban", " afg "]),
        ("ethiopia", ["ethiopia"]),
        ("zimbabwe", ["zimbabwe"]),
        ("lebanon", ["lebanon"]),
        ("china_hong_kong", ["chinese military", "cmic", "hong kong", " hk ", "uhrpa"]),
        ("election_interference", ["election", "eo13848"]),
        ("hostages", ["hostages"]),
        ("icc", ["icc"]),
        ("capta", ["capta"]),
    ]
    padded = f" {plain} "
    for concept, needles in rules:
        if any(n in padded for n in needles):
            return concept, "semantic_rule"
    return f"exact_{slug(s0)}", "exact_only"


def entity_type_concept(value):
    s = norm_value(value).lower()
    if s in {"p", "person", "individual"}:
        return "individual", "semantic_rule"
    if s in {"e", "entity", "organization", "organisation"}:
        return "entity", "semantic_rule"
    if s in {"ship", "vessel"}:
        return "vessel", "semantic_rule"
    if s == "aircraft":
        return "aircraft", "semantic_rule"
    if not s:
        return None, "blank"
    return f"exact_{slug(s)}", "exact_only"


def fetch_values(con, colrefs):
    out = defaultdict(Counter)
    for ref in colrefs:
        table, col = split_col(ref)
        rows = con.execute(
            f"""
            select cast("{col}" as varchar) as value, count(*) as n
            from "{table}"
            where "{col}" is not null and trim(cast("{col}" as varchar)) <> ''
            group by 1
            """
        ).fetchall()
        for value, n in rows:
            out[norm_value(value)][ref] += int(n)
    return out


def build_xw(con, colrefs, classifier, table_name):
    values = fetch_values(con, colrefs)
    rows = []
    for raw_value, source_counts in sorted(values.items(), key=lambda kv: slug(kv[0])):
        concept, basis = classifier(raw_value)
        if concept is None:
            continue
        confidence = "high" if basis == "semantic_rule" else "low"
        rows.append(
            {
                "concept_id": concept,
                "raw_value": raw_value,
                "normalized_value": slug(raw_value),
                "source_columns": "|".join(sorted(source_counts)),
                "row_count": sum(source_counts.values()),
                "mapping_confidence": confidence,
                "mapping_basis": basis,
            }
        )
    df = pd.DataFrame(rows)
    for col in ["concept_id", "raw_value", "normalized_value", "source_columns", "mapping_confidence", "mapping_basis"]:
        if col in df.columns:
            df[col] = df[col].astype("object")
    if "row_count" in df.columns:
        df["row_count"] = df["row_count"].astype("int64")
    out_dir = REF_TABLE_DIR / table_name
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{table_name}.csv"
    df.to_csv(csv_path, index=False)
    con.execute(f"drop table if exists {table_name}")
    con.register("_xw_df", df)
    con.execute(f"create table {table_name} as select * from _xw_df")
    con.unregister("_xw_df")
    return df, csv_path


def table_profile(con, ref, limit=5):
    table, col = split_col(ref)
    total, nonnull, distinct = con.execute(
        f"""
        select count(*),
               count("{col}"),
               count(distinct cast("{col}" as varchar))
        from "{table}"
        """
    ).fetchone()
    top = con.execute(
        f"""
        select cast("{col}" as varchar) as value, count(*) as n
        from "{table}"
        where "{col}" is not null and trim(cast("{col}" as varchar)) <> ''
        group by 1 order by n desc, value limit {limit}
        """
    ).fetchall()
    return {"rows": total, "nonnull": nonnull, "distinct": distinct, "top": top}


def coverage_direction(con, child_ref, parent_ref, classifier):
    child_table, child_col = split_col(child_ref)
    parent_table, parent_col = split_col(parent_ref)
    parent_values = [
        norm_value(r[0])
        for r in con.execute(
            f"""
            select distinct cast("{parent_col}" as varchar)
            from "{parent_table}"
            where "{parent_col}" is not null and trim(cast("{parent_col}" as varchar)) <> ''
            """
        ).fetchall()
    ]
    parent_concepts = {classifier(v)[0] for v in parent_values}
    parent_concepts.discard(None)
    child_rows = con.execute(
        f"""
        select cast("{child_col}" as varchar) as value, count(*) as n
        from "{child_table}"
        where "{child_col}" is not null and trim(cast("{child_col}" as varchar)) <> ''
        group by 1
        """
    ).fetchall()
    denom = sum(int(n) for _, n in child_rows)
    covered = 0
    misses = []
    exact_only_covered = 0
    for value, n in child_rows:
        concept, basis = classifier(value)
        n = int(n)
        if concept and concept in parent_concepts:
            covered += n
            if basis == "exact_only":
                exact_only_covered += n
        else:
            misses.append((norm_value(value), n))
    coverage = covered / denom if denom else 0.0
    return {
        "coverage": round(coverage, 4),
        "covered": covered,
        "denom": denom,
        "exact_only_covered": exact_only_covered,
        "top_misses": sorted(misses, key=lambda x: -x[1])[:8],
    }


def classify_crosswalk(edge):
    sem = edge.get("semantic_type")
    left = edge["left"]
    right = edge["right"]
    if sem in {"sanctions_program_code", "sanctions_regime"}:
        return "xw_sanctions_program", program_concept
    if sem == "entity_type":
        return "xw_entity_type", entity_type_concept
    return None, None


def crosswalk_reason(kind, best, edge):
    if kind is None:
        return "not_a_code_crosswalk_or_lossy_format_transform"
    if best["coverage"] < 0.9:
        misses = ", ".join(f"{v}({n})" for v, n in best["top_misses"][:4])
        if "fact_eu_sanction_entity" in edge["left"] + edge["right"] or "fact_uk_sanction_entity" in edge["left"] + edge["right"] or "fact_un_sanction_entity" in edge["left"] + edge["right"]:
            return f"different_authority_universe_or_broader_regime_scope; top_unmapped={misses}"
        return f"mapping_incomplete_or_different_population; top_unmapped={misses}"
    return "coverage_gate_passed"


def has_external_authority(ref):
    table, _ = split_col(ref)
    return table in {"fact_eu_sanction_entity", "fact_uk_sanction_entity", "fact_un_sanction_entity"}


def evaluate_crosswalks(con, rows):
    out = []
    for edge in rows:
        kind, classifier = classify_crosswalk(edge)
        if classifier is None:
            left_to_right = {"coverage": 0.0, "covered": 0, "denom": 0, "top_misses": []}
            right_to_left = {"coverage": 0.0, "covered": 0, "denom": 0, "top_misses": []}
        else:
            left_to_right = coverage_direction(con, edge["left"], edge["right"], classifier)
            right_to_left = coverage_direction(con, edge["right"], edge["left"], classifier)
        if right_to_left["coverage"] >= left_to_right["coverage"]:
            best = right_to_left
            direction = "right_to_left"
            child = edge["right"]
            parent = edge["left"]
        else:
            best = left_to_right
            direction = "left_to_right"
            child = edge["left"]
            parent = edge["right"]
        decision = "KEEP" if best["coverage"] >= 0.9 else "DROPPED_PARTIAL"
        forced_reason = None
        if kind == "xw_sanctions_program" and (has_external_authority(edge["left"]) or has_external_authority(edge["right"])):
            decision = "DROPPED_PARTIAL"
            forced_reason = "different_authority_universe_broad_regime_mapping_not_dependency"
        out.append(
            {
                "edge": f"{edge['left']} -> {edge['right']}",
                "left": edge["left"],
                "right": edge["right"],
                "semantic_type": edge.get("semantic_type"),
                "xw_table": kind,
                "coverage": best["coverage"],
                "decision": decision,
                "direction": direction,
                "child": child,
                "parent": parent,
                "cardinality": "M:N" if kind == "xw_sanctions_program" else "M:1",
                "left_to_right": left_to_right,
                "right_to_left": right_to_left,
                "reason": forced_reason or crosswalk_reason(kind, best, edge),
            }
        )
    return out


def is_generic_schema_match(edge):
    sem = edge.get("semantic_type")
    if sem in COMMON_SEMANTIC_TYPES:
        return True
    leaves = [split_col(edge["left"])[1].lower(), split_col(edge["right"])[1].lower()]
    for leaf in leaves:
        parts = set(re.split(r"[_\W]+", leaf))
        if leaf in COMMON_NAME_TOKENS or parts <= COMMON_NAME_TOKENS:
            return True
    return False


def prune_schema_matches(rows):
    kept = []
    pruned = []
    for edge in rows:
        overlap = float(edge.get("value_overlap") or 0)
        if is_generic_schema_match(edge):
            item = dict(edge)
            item["prune_reason"] = "generic_column_or_semantic_type"
            pruned.append(item)
        elif overlap >= 0.5 and edge.get("semantic_type") == "sanctions_program_code":
            kept.append(edge)
        else:
            item = dict(edge)
            item["prune_reason"] = "value_distribution_not_similar_enough"
            pruned.append(item)
    return kept, pruned


def parse_source(edge):
    m = re.search(r"source_id=([^;]+)", edge.get("evidence", ""))
    return m.group(1) if m else "unknown"


def prune_series(rows):
    by_source = defaultdict(list)
    for row in rows:
        by_source[parse_source(row)].append(row)
    kept_groups = []
    pruned = []
    for source, items in sorted(by_source.items()):
        if source == "ofac_recent_actions":
            members = sorted({x["a"] for x in items} | {x["b"] for x in items})
            kept_groups.append(
                {
                    "group_id": "series_ofac_recent_actions_by_action_date",
                    "source_id": source,
                    "members": members,
                    "evidence": "manifest order_key is YYYYMMDD action date; represented as one date-series group",
                    "original_pair_edges": len(items),
                }
            )
        elif source == "eo_pdfs":
            members = sorted({x["a"] for x in items} | {x["b"] for x in items})
            kept_groups.append(
                {
                    "group_id": "series_executive_orders_by_eo_number",
                    "source_id": source,
                    "members": members,
                    "evidence": "filenames share EO stem and numeric EO token sequence",
                    "original_pair_edges": len(items),
                }
            )
        else:
            for item in items:
                x = dict(item)
                x["prune_reason"] = "same_source_adjacent_only_no_true_date_or_version_stem"
                pruned.append(x)
    return kept_groups, pruned


def gl_lookup(con):
    rows = con.execute(
        """
        select gl_id, program_code, current_status, short_title, pdf_path
        from dim_general_license
        """
    ).fetchall()
    out = {}
    for gl_id, program, status, title, pdf in rows:
        out[Path(pdf).name] = {
            "gl_id": gl_id,
            "program_code": program,
            "current_status": status,
            "short_title": title,
        }
    return out


def summarize_doc(path, gl_meta):
    name = Path(path).name
    if name in gl_meta:
        m = gl_meta[name]
        return f"{name} 是 OFAC general license 文档；元数据标注为 {m['short_title']}，program_code={m['program_code']}，current_status={m['current_status']}。"
    if re.match(r"EO\d+\.pdf$", name):
        return f"{name} 是行政令 PDF，文件名携带 EO 编号 token。"
    if name.startswith("case_"):
        return f"{name} 是 OFAC enforcement case PDF，case id 来自文件名哈希。"
    if name.endswith(".html"):
        return f"{name} 是本地捕获的 OFAC HTML 文档。"
    return f"{name} 是本场景输出目录下的文档资产。"


def semantic_summary(con, ref):
    profile = table_profile(con, ref, limit=3)
    top = ", ".join(f"{v}:{n}" for v, n in profile["top"])
    return f"{ref} 共 {profile['rows']} 行，非空 {profile['nonnull']}，distinct={profile['distinct']}；top 值为 {top}。"


def make_review_cards(con, semantic_rows, doc_rows, crosswalk_results, schema_pruned):
    cards = []
    meta = gl_lookup(con)

    for row in doc_rows:
        if row.get("needs_human") or row.get("strength") == "low":
            cards.append(
                {
                    "pair": [row["a"], row["b"]],
                    "A_summary": summarize_doc(row["a"], meta),
                    "B_summary": summarize_doc(row["b"], meta),
                    "why_related": row.get("evidence", ""),
                    "where_related": "文件名 token、source_id、文件大小相近度；未读取正文确认同一法律授权链。",
                    "impact_if_wrong": "如果误判为相关，会把不同 GL 编号或不同项目许可证串成依赖，影响版本链/授权范围推断；不影响表级 join。",
                    "suggested": "uncertain",
                }
            )

    for row in semantic_rows:
        if row.get("needs_human") or row.get("strength") == "low":
            cards.append(
                {
                    "pair": [row.get("left"), row.get("right")],
                    "A_summary": semantic_summary(con, row.get("left")),
                    "B_summary": semantic_summary(con, row.get("right")),
                    "why_related": row.get("evidence", ""),
                    "where_related": f"字段 {row.get('left')} 与 {row.get('right')}，semantic_type={row.get('semantic_type')}",
                    "impact_if_wrong": "如果误判为可 join，会造成出生日期粒度/格式不同导致的虚假匹配。",
                    "suggested": "not_related",
                }
            )

    for row in crosswalk_results:
        if row["decision"] == "DROPPED_PARTIAL" and (
            row["coverage"] >= 0.3 or row["semantic_type"] in {"date_of_birth", "sanctions_regime"}
        ):
            cards.append(
                {
                    "pair": [row["left"], row["right"]],
                    "A_summary": semantic_summary(con, row["left"]),
                    "B_summary": semantic_summary(con, row["right"]),
                    "why_related": f"候选 crosswalk，最佳方向 {row['direction']} 覆盖率 {row['coverage']}，原因：{row['reason']}",
                    "where_related": f"使用 {row.get('xw_table') or 'no_xw'}；left_to_right={row['left_to_right']['coverage']}，right_to_left={row['right_to_left']['coverage']}",
                    "impact_if_wrong": "如果强行保留，会把大量无法映射的清单/制度行当成真实依赖，造成错 join 或漏掉孤儿总体。",
                    "suggested": "not_related" if row["coverage"] < 0.5 else "uncertain",
                }
            )

    for row in schema_pruned:
        overlap = float(row.get("value_overlap") or 0)
        if overlap >= 0.3:
            cards.append(
                {
                    "pair": [row["left"], row["right"]],
                    "A_summary": semantic_summary(con, row["left"]),
                    "B_summary": semantic_summary(con, row["right"]),
                    "why_related": row.get("evidence", ""),
                    "where_related": f"被剪枝原因：{row.get('prune_reason')}; value_overlap={overlap}",
                    "impact_if_wrong": "如果把通用字段匹配当依赖，会引入只因同源/同日期/同类型而成立的伪 join。",
                    "suggested": "not_related",
                }
            )
    return cards


def yaml_quote(s):
    return json.dumps(s, ensure_ascii=False)


def write_modeling_section(crosswalk_results, schema_kept, schema_pruned, series_groups, series_pruned):
    text = MODELING.read_text()
    marker = "\n# ---------------------------------------------------------------------------\n# Stage-1 land/prune audit"
    if marker in text:
        text = text[: text.index(marker)].rstrip() + "\n"

    kept = [x for x in crosswalk_results if x["decision"] == "KEEP"]
    dropped = [x for x in crosswalk_results if x["decision"] == "DROPPED_PARTIAL"]

    lines = [
        "",
        "# ---------------------------------------------------------------------------",
        "# Stage-1 land/prune audit",
        "# ---------------------------------------------------------------------------",
        "",
        "stage1_land_prune:",
        "  agent: s1land-ofac_sanctions",
        "  generated_at: 2026-07-08",
        "  crosswalk_join_policy: \"KEEP only when child rows map to parent via xw_* with coverage >= 0.9; otherwise DROPPED_PARTIAL and not counted as dependency.\"",
        "  xw_tables:",
        "    - { name: xw_sanctions_program, path: output/datasets/reference/tables/xw_sanctions_program/xw_sanctions_program.csv, basis: \"custom sanctions program/regime values inferred from local OFAC/FAQ/EU/UK/UN data\" }",
        "    - { name: xw_entity_type, path: output/datasets/reference/tables/xw_entity_type/xw_entity_type.csv, basis: \"P/E/ship/vessel/aircraft entity type normalization inferred from local data\" }",
        "  crosswalk_kept:",
    ]
    if kept:
        for x in kept:
            lines.append(
                "    - { edge: "
                + yaml_quote(x["edge"])
                + f", join_via: {x['xw_table']}, child: {x['child']}, parent: {x['parent']}, cardinality: \"{x['cardinality']}\", coverage: {x['coverage']} }}"
            )
    else:
        lines.append("    []")

    lines.append("  crosswalk_dropped_partial:")
    for x in dropped:
        lines.append(
            "    - { edge: "
            + yaml_quote(x["edge"])
            + f", coverage: {x['coverage']}, reason: "
            + yaml_quote(x["reason"])
            + " }"
        )

    lines.extend(
        [
            "  schema_match_prune:",
            f"    kept: {len(schema_kept)}",
            f"    pruned: {len(schema_pruned)}",
            "    kept_edges:",
        ]
    )
    for x in schema_kept:
        lines.append(
            "      - { edge: "
            + yaml_quote(f"{x['left']} <-> {x['right']}")
            + f", semantic_type: {x.get('semantic_type')}, value_overlap: {x.get('value_overlap')} }}"
        )

    lines.extend(
        [
            "  doc_series_groups:",
            f"    kept_groups: {len(series_groups)}",
            f"    pruned_pair_edges: {len(series_pruned)}",
            "    groups:",
        ]
    )
    for g in series_groups:
        lines.append(
            f"      - {{ group_id: {g['group_id']}, source_id: {g['source_id']}, original_pair_edges: {g['original_pair_edges']}, evidence: "
            + yaml_quote(g["evidence"])
            + " }"
        )
    lines.extend(
        [
            "  review_cards_path: output/audit/stage1_review_cards_ofac_sanctions.json",
            "",
        ]
    )
    MODELING.write_text(text.rstrip() + "\n" + "\n".join(lines))


def main():
    if not (ROOT / "modeling.yaml.bak_stage1").exists():
        (ROOT / "modeling.yaml.bak_stage1").write_text(MODELING.read_text())

    semantic = read_jsonl(SEMANTIC_REGISTER)
    docdoc = read_jsonl(DOCDOC_REGISTER)
    crosswalk_edges = [x for x in semantic if x.get("relation") == "CROSSWALK_JOIN"]
    schema_edges = [x for x in semantic if x.get("relation") == "SCHEMA_MATCH"]
    series_edges = [x for x in docdoc if x.get("type") == "SERIES"]

    con = duckdb.connect(str(DB))
    xw_program, program_csv = build_xw(con, PROGRAM_COLUMNS, program_concept, "xw_sanctions_program")
    xw_entity_type, entity_csv = build_xw(con, ENTITY_TYPE_COLUMNS, entity_type_concept, "xw_entity_type")

    crosswalk_results = evaluate_crosswalks(con, crosswalk_edges)
    schema_kept, schema_pruned = prune_schema_matches(schema_edges)
    series_groups, series_pruned = prune_series(series_edges)
    review_cards = make_review_cards(con, semantic, docdoc, crosswalk_results, schema_pruned)

    REVIEW_CARDS.write_text(json.dumps(review_cards, ensure_ascii=False, indent=2))

    examples = []
    for x in sorted(crosswalk_results, key=lambda r: (r["decision"] != "KEEP", -r["coverage"], r["edge"]))[:12]:
        examples.append({"edge": x["edge"], "coverage": x["coverage"], "decision": x["decision"]})
    if not any(x["decision"] == "DROPPED_PARTIAL" for x in examples):
        d = next(x for x in crosswalk_results if x["decision"] == "DROPPED_PARTIAL")
        examples.append({"edge": d["edge"], "coverage": d["coverage"], "decision": d["decision"]})

    audit = {
        "scenario": "ofac_sanctions",
        "crosswalk": {
            "kept": sum(1 for x in crosswalk_results if x["decision"] == "KEEP"),
            "dropped_partial": sum(1 for x in crosswalk_results if x["decision"] == "DROPPED_PARTIAL"),
            "xw_tables_built": 2,
            "examples": examples,
        },
        "prune": {
            "schema_match_kept": len(schema_kept),
            "schema_match_pruned": len(schema_pruned),
            "series_kept_groups": len(series_groups),
            "series_pruned": len(series_pruned),
        },
        "review_cards": len(review_cards),
    }
    STAGE_AUDIT.write_text(json.dumps(audit, ensure_ascii=False, indent=2))

    sidecar = AUDIT / "stage1_land_ofac_sanctions_details.json"
    sidecar.write_text(
        json.dumps(
            {
                "crosswalk_results": crosswalk_results,
                "schema_match_kept": schema_kept,
                "schema_match_pruned": schema_pruned,
                "series_groups": series_groups,
                "series_pruned": series_pruned,
                "xw_tables": [str(program_csv.relative_to(ROOT)), str(entity_csv.relative_to(ROOT))],
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    write_modeling_section(crosswalk_results, schema_kept, schema_pruned, series_groups, series_pruned)
    con.close()

    print(json.dumps(audit, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
