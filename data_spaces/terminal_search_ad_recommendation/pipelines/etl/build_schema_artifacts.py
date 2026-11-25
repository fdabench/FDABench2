#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "output" / "duckdb" / "terminal_search_ad_recommendation.duckdb"
SCHEMA = ROOT / "output" / "schema"

XWALKS = {
    "xw_stage1_category_tokens": ("source_table", "source_column", "normalized_token"),
    "xw_stage1_datetime_utc": ("source_table", "source_column", "utc_timestamp"),
    "xw_stage1_mobile_app_package": ("source_table", "source_column", "normalized_package"),
    "xw_stage1_iab_taxonomy_labels": ("taxonomy_table", "source_column", "normalized_label"),
}
MIN_ROWS = 1

NO_BRIDGE = {"xw_stage1_datetime_utc"}

REFERENCE_TABLES = {
    "audience_taxonomy_iab_audience_taxonomy",
    "audience_taxonomy_iab_content_taxonomy",
}


def q1(con, sql):
    return con.execute(sql).fetchone()[0]


def direct_joins(con):
    out = []
    for xw, (tcol, ccol, ncol) in XWALKS.items():
        pairs = con.execute(
            f'SELECT "{tcol}", "{ccol}" FROM "{xw}" GROUP BY 1, 2 ORDER BY 1, 2'
        ).fetchall()
        for base, col in pairs:
            sql = (
                f'SELECT * FROM "{base}" a\n'
                f'  JOIN "{xw}" x ON CAST(a."{col}" AS VARCHAR) = x."raw_value"\n'
                f'  AND x."{tcol}" = \'{base}\' AND x."{ccol}" = \'{col}\''
            )
            n = q1(con, f"SELECT count(*) FROM ({sql})")
            if n < MIN_ROWS:
                continue
            matched = q1(
                con,
                f'SELECT count(*) FROM "{base}" a WHERE EXISTS ('
                f'SELECT 1 FROM "{xw}" x WHERE CAST(a."{col}" AS VARCHAR) = x."raw_value"'
                f' AND x."{tcol}" = \'{base}\' AND x."{ccol}" = \'{col}\')',
            )
            total = q1(con, f'SELECT count(*) FROM "{base}"')
            out.append(
                dict(
                    left_table=base, left_col=col, right_table=xw, right_col="raw_value",
                    type="CERTIFIED_HARD", join="direct", strength="high",
                    key_coverage=round(matched / total, 4) if total else 0.0,
                    matched_rows=n, sql=sql,
                )
            )
    return out


def hour_joins(con):
    out = []
    cands = [
        ("ad_event_avazu_ctr", "hour", "raw_hour"),
        ("content_interaction_mind_news_rec", "hour", "hour_label"),
    ]
    for base, col, right_col in cands:
        sql = (
            f'SELECT * FROM "{base}" a\n'
            f'  JOIN "xw_stage1_hour_label" h ON CAST(a."{col}" AS VARCHAR) = h."{right_col}"'
        )
        n = q1(con, f"SELECT count(*) FROM ({sql})")
        if n < MIN_ROWS:
            continue
        total = q1(con, f'SELECT count(*) FROM "{base}"')
        out.append(
            dict(
                left_table=base, left_col=col, right_table="xw_stage1_hour_label",
                right_col=right_col, type="CERTIFIED_HARD", join="direct", strength="high",
                key_coverage=round(n / total, 4) if total else 0.0, matched_rows=n, sql=sql,
            )
        )
    return out


def two_hop_joins(con):
    out = []
    for xw, (tcol, ccol, ncol) in XWALKS.items():
        if xw in NO_BRIDGE:
            continue
        pairs = con.execute(
            f'SELECT "{tcol}", "{ccol}" FROM "{xw}" GROUP BY 1, 2'
        ).fetchall()
        for i, (ta, ca) in enumerate(pairs):
            for tb, cb in pairs[i + 1:]:
                if ta == tb:
                    continue
                if ta in REFERENCE_TABLES and tb in REFERENCE_TABLES:
                    continue
                sql = (
                    f'SELECT * FROM "{ta}" a\n'
                    f'  JOIN "{xw}" xa ON CAST(a."{ca}" AS VARCHAR) = xa."raw_value"'
                    f' AND xa."{tcol}" = \'{ta}\' AND xa."{ccol}" = \'{ca}\'\n'
                    f'  JOIN "{xw}" xb ON xa."{ncol}" = xb."{ncol}"'
                    f' AND xb."{tcol}" = \'{tb}\' AND xb."{ccol}" = \'{cb}\'\n'
                    f'  JOIN "{tb}" b ON CAST(b."{cb}" AS VARCHAR) = xb."raw_value"'
                )
                n = q1(con, f"SELECT count(*) FROM ({sql})")
                if n < MIN_ROWS:
                    continue
                out.append(
                    dict(
                        left_table=ta, left_col=ca, right_table=tb, right_col=cb,
                        type="SEMANTIC_BRIDGE", join="via",
                        via={"table": xw, "on": ncol},
                        strength="high" if n >= 1000 else "medium",
                        matched_rows=n, sql=sql,
                    )
                )
    return out


def er_diagram(con, joins):
    edges = {}
    for j in joins:
        pair = tuple(sorted((j["left_table"], j["right_table"])))
        label = (
            f'{j["left_col"]}={j["right_col"]}'
            if j["join"] == "direct"
            else f'{j["left_col"]}~{j["right_col"]} via {j["via"]["table"]}'
        )
        e = edges.setdefault(pair, {"label": label, "n": 0, "direct": j["join"] == "direct"})
        e["n"] += 1
    lines = ["erDiagram"]
    for (a, b), e in sorted(edges.items()):
        extra = f' (+{e["n"] - 1} more)' if e["n"] > 1 else ""
        card = "||--o{" if e["direct"] else "}o--o{"
        lines.append(f'  {a.upper():42s} {card} {b.upper():42s} : "{e["label"]}{extra}"')
    return "\n".join(lines) + "\n"


def table_inventory(con):
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='main' ORDER BY 1"
    ).fetchall()
    out = [
        "# terminal_search_ad_recommendation — 表清单(自动生成自 duckdb,当前真值)",
        "",
        "| table | rows | cols |",
        "|---|--:|--:|",
    ]
    for (t,) in rows:
        n = q1(con, f'SELECT count(*) FROM "{t}"')
        c = q1(
            con,
            "SELECT count(*) FROM information_schema.columns "
            f"WHERE table_schema='main' AND table_name='{t}'",
        )
        out.append(f"| {t} | {n} | {c} |")
    return "\n".join(out) + "\n"


def main():
    con = duckdb.connect(str(DB), read_only=True)
    joins = direct_joins(con) + hour_joins(con) + two_hop_joins(con)
    joins.sort(key=lambda j: (j["left_table"], j["left_col"], j["right_table"]))

    doc = {
        "scenario": "terminal_search_ad_recommendation",
        "generated_from": (
            "output/duckdb/terminal_search_ad_recommendation.duckdb "
            "(scripts/build_schema_artifacts.py, crosswalk-spine discovery)"
        ),
        "note": (
            "every join here was executed against duckdb and returned rows. "
            "`join: direct` binds a base column to an xw_stage1_* crosswalk via raw_value, "
            "scoped by the crosswalk's provenance columns. `join: via` is a two-hop "
            "semantic bridge between two base tables through the crosswalk's normalized "
            "column. Use the `sql` field verbatim. key_coverage is the share of left-table "
            "rows that find at least one match."
        ),
        "n_joins": len(joins),
        "unjoined_tables": sorted(
            {t for (t,) in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='main'"
            ).fetchall()}
            - {j["left_table"] for j in joins}
            - {j["right_table"] for j in joins}
        ),
        "joins": joins,
    }
    (SCHEMA / "join_map.yaml").write_text(
        yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=140)
    )
    (SCHEMA / "er_diagram.mmd").write_text(er_diagram(con, joins))
    (SCHEMA / "table_inventory.md").write_text(table_inventory(con))
    print(f"joins={len(joins)} "
          f"direct={sum(1 for j in joins if j['join']=='direct')} "
          f"via={sum(1 for j in joins if j['join']=='via')}")
    con.close()


if __name__ == "__main__":
    main()
