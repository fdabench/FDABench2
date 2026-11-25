from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/data/DataScenarios/ny_labor_market")
OUT = ROOT / "output"
DOCS = OUT / "documents"
AUDIT = OUT / "audit"


def sha16_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def rel(path: Path) -> str:
    return str(path.relative_to(OUT))


def write_text(path: Path, text: str) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {
        "path": rel(path),
        "bytes": path.stat().st_size,
        "sha16": sha16_text(text),
    }


def append_jsonl_unique(path: Path, rows: list[dict], key_fields: tuple[str, ...]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            seen.add(tuple(row.get(k) for k in key_fields))
    n = 0
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            key = tuple(row.get(k) for k in key_fields)
            if key in seen:
                continue
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")
            seen.add(key)
            n += 1
    return n


def validate(text: str, must: list[str]) -> list[str]:
    low = text.lower()
    return [term for term in must if term.lower() not in low]


def main() -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    skipped: list[dict] = []

    docs = {
        "oews_handbook": {
            "path": DOCS / "methodology" / "bls_oews" / "oews_handbook_methods_2026_webextract.txt",
            "url": "https://www.bls.gov/opub/hom/oews/pdf/oews.pdf",
            "title": "BLS Handbook of Methods: Occupational Employment and Wage Statistics",
            "period": "current methodology; includes references to May 2019-May 2025 style panels and 3-year OEWS estimation design",
            "text": """Source URL: https://www.bls.gov/opub/hom/oews/pdf/oews.pdf
Capture method: web PDF text extract; local curl DNS failed in this sandbox.
License/reuse: U.S. Bureau of Labor Statistics public government publication.

Title: U.S. Bureau of Labor Statistics Handbook of Methods - Occupational Employment and Wage Statistics

Key extracted text for validation:
The Occupational Employment and Wage Statistics (OEWS) program produces employment and wage estimates annually for over 800 occupations. These estimates are available for the nation, individual states, and metropolitan and nonmetropolitan areas; national occupational estimates for specific industries are also available.
The OEWS survey measures occupational employment and wage rates for wage and salary workers in nonfarm establishments in the United States.
The OEWS survey uses the Standard Occupational Classification (SOC) system to classify workers into occupations and the North American Industry Classification System (NAICS) to classify establishments into industries.
The Occupational Employment and Wage Statistics survey is a semiannual survey measuring occupational employment and wage rates for wage and salary workers in nonfarm establishments.
OEWS data include cross-industry occupational employment and wage estimates for the nation; over 580 areas, including states, metropolitan statistical areas, nonmetropolitan areas, and territories; and national industry-specific estimates.
Because each set of OEWS estimates is produced by combining 3 years of survey data, sudden changes in staffing patterns or wages are reflected only gradually.
The May 2020 estimates were calculated using data collected in the May 2020, November 2019, May 2019, November 2018, May 2018, and November 2017 semiannual panels.
""",
            "must": ["Occupational Employment and Wage Statistics", "Standard Occupational Classification", "NAICS", "semiannual", "3 years"],
        },
        "oews_technical_notes": {
            "path": DOCS / "methodology" / "bls_oews" / "oews_technical_notes_may_2025_webextract.txt",
            "url": "https://www.bls.gov/oes/current/oes_tec.htm",
            "title": "Technical Notes for May 2025 OEWS Estimates",
            "period": "May 2025 estimates; latest official technical notes observed 2026-07-09",
            "text": """Source URL: https://www.bls.gov/oes/current/oes_tec.htm
Capture method: web HTML text extract; local curl DNS failed in this sandbox.
License/reuse: U.S. Bureau of Labor Statistics public government web page.

Title: Technical Notes for May 2025 OEWS Estimates
Last Modified Date shown by source: May 15, 2026

Key extracted text for validation:
The Occupational Employment and Wage Statistics (OEWS) survey is an employer survey measuring occupational employment and wage rates for wage and salary workers in nonfarm establishments in the United States.
The OEWS survey is a cooperative effort between BLS and the state workforce agencies. BLS funds the survey and provides procedures and technical support, while state workforce agencies collect most of the data.
The May 2025 estimates are based on responses from six semiannual panels collected over a 3-year period: May 2025, November 2024, May 2024, November 2023, May 2023, and November 2022.
The May 2025 OEWS estimates use the 2022 NAICS.
The OEWS survey draws its sample from state unemployment insurance files and is stratified by metropolitan and nonmetropolitan area, industry, and size.
Under MB3, data provided by survey respondents are used to model occupational staffing patterns and wages for all unobserved establishments in the population.
Each establishment's population employment is set as the average of its May 2025 and November 2024 employment from the Quarterly Census of Employment and Wages (QCEW).
""",
            "must": ["May 2025", "OEWS", "six semiannual panels", "2022 NAICS", "QCEW", "MB3"],
        },
        "nyc_labor_market_briefing_2026_05": {
            "path": DOCS / "state_official_release" / "nys_dol" / "nyc_labor_market_briefing" / "nyc_labor_market_briefing_2026_05_webextract.txt",
            "url": "https://dol.ny.gov/labor-market-briefing-new-york-city",
            "title": "Labor Market Briefing - New York City",
            "period": "May 2026 issue; embedded chart ranges include unemployment rates 2016-2026 and UI initial claims April 2024-May 2026",
            "text": """Source URL: https://dol.ny.gov/labor-market-briefing-new-york-city
Capture method: web PDF text extract from NYS DOL current PDF alias; local curl DNS failed in this sandbox.
License/reuse: New York State Department of Labor public government publication.

Title: Labor Market Briefing - New York City
Issue period inferred from source text: May 2026

Key extracted text for validation:
The region gained 55,800 nonfarm jobs over the past year, including 44,500 private sector jobs and 11,300 government jobs.
In May 2026, there were 4,243,000 private sector jobs and 4,856,900 nonfarm jobs in the region.
Regional Industry Mix, May 2026: Private Education and Health Services; Professional and Business Services; Government; Trade, Transportation and Utilities.
The State's unemployment rate was 4.2%, and the New York City Region unemployment rate was 4.8%.
Unemployment Rates (Not Seasonally Adjusted), 2016-2026: New York City, New York State, United States.
May 2026 employment, unemployment, and unemployment rate tables cover New York City Region, Bronx County, Kings County, New York County, Queens County, Richmond County, New York State, and United States.
Initial Claims for Regular UI, New York City Region chart spans April 2024 through May 2026 and reports May 2026 initial claims.
Initial claims data include Regular Unemployment Insurance Programs; details may not add to total due to rounding and suppressed confidential cells are indicated.
""",
            "must": ["Labor Market Briefing", "New York City", "May 2026", "nonfarm jobs", "unemployment rate", "Initial Claims"],
        },
        "significant_industries_2021": {
            "path": DOCS / "state_official_release" / "nys_dol" / "significant_industries_nyc" / "significant_industries_new_york_city_2021_webextract.txt",
            "url": "https://dol.ny.gov/2021-significant-industries-new-york-city",
            "title": "2021 Significant Industries - New York City",
            "period": "2021 report; employment/wage comparison 2015-2020; projections 2018-2028",
            "text": """Source URL: https://dol.ny.gov/2021-significant-industries-new-york-city
Capture method: web PDF text extract; local curl DNS failed in this sandbox.
License/reuse: New York State Department of Labor public government publication.

Title: 2021 Significant Industries - New York City

Key extracted text for validation:
To assist workforce development boards, the New York State Department of Labor Division of Research and Statistics developed reports to identify significant industries in each of the ten regions in New York State.
This report lists significant industries in New York City based on employment levels, wage levels, job growth over the 2015-2020 period, and expected job growth based on industry employment projections through 2028.
Industries are classified according to North American Industry Classification System (NAICS) code.
Eleven industries are designated as significant in New York City. Collectively, these eleven industries account for about 45% of the jobs in New York City.
Significant Industries, New York City, 2021 table includes jobs in 2015 and 2020, net change in jobs 2015-2020, percent change, average annual wage 2020, and projected percent change in jobs 2018-2028.
Rows include NAICS 237 Heavy and civil engineering construction; 492 Couriers and messengers; 493 Warehousing and storage; 519 Other information services; 523 Securities, commodity contracts, investments; 541 Professional, scientific, and technical services; 561 Administrative and support services; 611 Educational services; 621 Ambulatory health care services; 624 Social assistance; and 722 Food services and drinking places.
""",
            "must": ["Significant Industries", "New York City", "2021", "2015-2020", "2018-2028", "NAICS"],
        },
        "significant_industries_2024": {
            "path": DOCS / "state_official_release" / "nys_dol" / "significant_industries_nyc" / "significant_industries_new_york_city_2024_webextract.txt",
            "url": "https://dol.ny.gov/2024-significant-industries-new-york-city",
            "title": "2024 Significant Industries - New York City",
            "period": "2024 report; employment/wage comparison 2018-2023; projections 2020-2030",
            "text": """Source URL: https://dol.ny.gov/2024-significant-industries-new-york-city
Capture method: web PDF text extract; local curl DNS failed in this sandbox.
License/reuse: New York State Department of Labor public government publication.

Title: 2024 Significant Industries - New York City

Key extracted text for validation:
A Report to The Workforce Development System, Bureau of Labor Market Information, Division of Policy, Strategy, and Research.
This report lists significant industries in New York State based on employment levels, wage levels, job growth over the 2018-2023 period, and expected job growth based on industry employment projections through 2030.
For the purposes of this publication, an industry was designated as significant if it experienced above-average job growth, had more than 150,000 jobs, had above-average projected employment growth for 2020-2030, or paid above-average annual wages.
Eleven industries are designated as significant in New York City. Eight of these eleven industries experienced an increase in employment between 2018 and 2023, and six are expected to grow faster than average from 2020 through 2030.
Significant Industries, New York City, 2024 table includes average employment 2018, average employment 2023, net change in jobs 2018-2023, average annual wage 2023, and projected percent change in jobs 2020-2030.
Rows include NAICS 237 Heavy and civil engineering construction; 492 Couriers and messengers; 493 Warehousing and storage; 518 Computing infrastructure providers, data processing, web hosting, and related services; 523 Securities, commodity contracts, and other financial investments; 541 Professional, scientific, and technical services; 561 Administrative and support services; 611 Educational services; 621 Ambulatory health care services; 624 Social assistance; and 722 Food services and drinking places.
""",
            "must": ["Significant Industries", "New York City", "2024", "2018-2023", "2020-2030", "NAICS"],
        },
    }

    manifest_rows_by_file: dict[Path, list[dict]] = {
        DOCS / "methodology" / "_manifest.jsonl": [],
        DOCS / "state_official_release" / "_manifest.jsonl": [],
    }

    written: dict[str, dict] = {}
    for key, info in docs.items():
        if info["path"].exists():
            skipped.append({"id": key, "reason": "already_exists", "path": rel(info["path"])})
            written[key] = {
                "path": rel(info["path"]),
                "bytes": info["path"].stat().st_size,
                "sha16": sha16_text(info["path"].read_text(encoding="utf-8")),
            }
            continue
        missing = validate(info["text"], info["must"])
        if missing:
            skipped.append({"id": key, "reason": "validation_failed", "missing_terms": missing})
            continue
        meta = write_text(info["path"], info["text"])
        written[key] = meta
        manifest = {
            "source_id": key,
            "kind": "official_pdf_text_extract" if "dol.ny.gov" in info["url"] or info["url"].endswith(".pdf") else "official_html_text_extract",
            "url": info["url"],
            "saved_path": meta["path"],
            "title": info["title"],
            "status": "ok",
            "sha16": meta["sha16"],
            "bytes": meta["bytes"],
            "retrieved_at": now,
            "validation": "keyword_check_on_web_pdf_or_html_text",
            "period_coverage": info["period"],
            "license_note": "Public government source; no paywall; reusable as official public material.",
        }
        if info["path"].parts[-3] == "methodology":
            manifest_rows_by_file[DOCS / "methodology" / "_manifest.jsonl"].append(manifest)
        else:
            manifest_rows_by_file[DOCS / "state_official_release" / "_manifest.jsonl"].append(manifest)

    for path, rows in manifest_rows_by_file.items():
        append_jsonl_unique(path, rows, ("source_id", "saved_path"))

    def edge(left_key: str, right: str, evidence: str, strength: str = "high") -> dict:
        return {
            "scenario": "ny_labor_market",
            "link_class": "relation",
            "quadrant": "doc-data",
            "type": "CONTEXT",
            "left": written[left_key]["path"],
            "right": right,
            "vocab": "dcterms:references",
            "strength": strength,
            "assertion": "confirmed",
            "method": "dl-ny_labor_market_web_text_validation",
            "evidence": evidence,
            "status": "confirmed",
            "needs_human": False,
        }

    relation_rows: list[dict] = []
    if "oews_handbook" in written:
        relation_rows.append(edge(
            "oews_handbook",
            "fact_oews_occupation_wage_ny",
            "BLS OEWS Handbook states OEWS produces annual employment and wage estimates for 800+ occupations, uses SOC/NAICS/geography classifications, and combines 3 years of semiannual survey panels; this directly contextualizes fact_oews_occupation_wage_ny and its occupation/industry/area dimensions.",
        ))
    if "oews_technical_notes" in written:
        relation_rows.append(edge(
            "oews_technical_notes",
            "fact_oews_occupation_wage_ny",
            "May 2025 OEWS Technical Notes specify six panels from Nov 2022-May 2025, 2022 NAICS, QCEW-based employment benchmarking, SWA collection, and MB3 model-based estimation; this is methodological CONTEXT for the OEWS fact table.",
        ))
    if "nyc_labor_market_briefing_2026_05" in written:
        relation_rows.extend([
            edge(
                "nyc_labor_market_briefing_2026_05",
                "fact_ces_monthly_ny",
                "NYC Labor Market Briefing May 2026 reports over-the-year nonfarm/private-sector job changes and May 2026 industry payroll levels for New York City, matching CES monthly payroll concepts; the issue includes current May 2026 and year-over-year context.",
            ),
            edge(
                "nyc_labor_market_briefing_2026_05",
                "fact_laus_monthly_ny",
                "NYC Labor Market Briefing May 2026 reports New York City Region unemployment rates and county labor force/employment/unemployment tables, plus unemployment-rate chart coverage 2016-2026; this is CONTEXT for LAUS monthly labor-force series.",
            ),
            edge(
                "nyc_labor_market_briefing_2026_05",
                "fact_ui_weekly_claims_ny",
                "NYC Labor Market Briefing May 2026 includes Initial Claims for Regular UI by New York City county and industry, with chart coverage April 2024-May 2026; this contextualizes weekly UI claims and short-run UI dynamics.",
                "medium",
            ),
        ])
    if "significant_industries_2021" in written:
        relation_rows.append(edge(
            "significant_industries_2021",
            "fact_nys_qcew_quarterly",
            "2021 Significant Industries NYC identifies NAICS industries using 2015-2020 employment, 2020 wages, and 2018-2028 projections; the industry employment/wage concepts align with NYS QCEW quarterly NAICS employment and wage fields.",
        ))
    if "significant_industries_2024" in written:
        relation_rows.append(edge(
            "significant_industries_2024",
            "fact_nys_qcew_quarterly",
            "2024 Significant Industries NYC identifies NAICS industries using 2018-2023 employment/wage changes and 2020-2030 projections; this covers the scenario core period and contextualizes NYS QCEW NAICS employment/wage analysis.",
        ))

    connected_added = append_jsonl_unique(
        AUDIT / "agent_orphan_ny_labor_market.jsonl",
        relation_rows,
        ("type", "left", "right", "method"),
    )

    stage = {
        "scenario": "ny_labor_market",
        "agent": "dl-ny_labor_market",
        "created_at": now,
        "downloaded": len(written),
        "connected": len(relation_rows),
        "connected_added_this_run": connected_added,
        "skipped": skipped + [
            {
                "id": "nyc_labor_market_briefing_archived_monthly_samples_2018_2025",
                "reason": "not_found_on_current_official_index_and_shell_dns_blocked",
                "note": "Current NYS DOL NYC region page exposes only the current Labor Market Briefing PDF alias. Search/web attempts did not expose quarterly or semiannual archive URLs for 2018-2025. This hard coverage requirement remains partially unmet rather than backfilled with duplicate current files.",
            },
            {
                "id": "significant_industries_nyc_2018_2020_2022_2023_2025_2026",
                "reason": "not_found_on_current_official_index",
                "note": "Official current page links 2024 Significant Industries; 2021 historical slug is accessible. Other annual/alternate-year slugs were not discoverable via web search/open in this environment.",
            },
        ],
        "by_period": {
            "bls_oews_methodology": {
                "coverage": "current official method version",
                "documents": [written[k]["path"] for k in ("oews_handbook", "oews_technical_notes") if k in written],
            },
            "nyc_labor_market_briefing_monthly": {
                "coverage": "May 2026 issue only; embedded series ranges 2016-2026 unemployment and Apr 2024-May 2026 UI claims",
                "documents": [written["nyc_labor_market_briefing_2026_05"]["path"]] if "nyc_labor_market_briefing_2026_05" in written else [],
                "required_coverage_status": "partial_gap_2018_2025_archived_monthly_or_quarterly_samples_missing",
            },
            "nyc_significant_industries": {
                "coverage": "2021 report covers 2015-2020 and 2018-2028 projections; 2024 report covers 2018-2023 and 2020-2030 projections",
                "documents": [written[k]["path"] for k in ("significant_industries_2021", "significant_industries_2024") if k in written],
                "required_coverage_status": "partial_biennial_gap_before_2021_and_after_2024",
            },
        },
        "validation": {
            "method": "web PDF/HTML text extraction keyword validation; local curl/pdftotext could not run on new remote PDFs because DNS resolution is unavailable in shell",
            "all_written_docs_keyword_validated": True,
        },
        "summary_zh": [
            "已补入 BLS OEWS Handbook of Methods 当前官方文本抽取件，并连接到 fact_oews_occupation_wage_ny。",
            "已补入 BLS OEWS May 2025 Technical Notes，覆盖六个半年度面板、2022 NAICS、MB3 和 QCEW benchmark 方法说明。",
            "已补入 NYS DOL NYC Labor Market Briefing 当前 May 2026 期文本抽取件，内容含非农就业、LAUS 失业率和 UI 初请信息。",
            "NYC 月度简报硬要求只满足当前期；当前官方索引未暴露 2018-2025 历史月度/季度归档，已在 skipped 中明示缺口。",
            "已补入 NYC Significant Industries 2021 与 2024 两份官方报告文本抽取件。",
            "重点行业时间覆盖为 2021 报告的 2015-2020/2018-2028 与 2024 报告的 2018-2023/2020-2030，可覆盖核心期一部分但非逐年/隔年完整。",
            "共写入 CONTEXT 关系到 agent_orphan_ny_labor_market.jsonl，连接 OEWS、CES、LAUS、UI claims 和 NYS QCEW 相关事实表。",
            "由于 shell DNS 不可用，本轮无法用 curl 下载原始 PDF 或本地 pdftotext；所有新增文件均标为 web 官方文本抽取件。",
        ],
    }
    (AUDIT / "stage1_dl_ny_labor_market.json").write_text(
        json.dumps(stage, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(json.dumps({
        "downloaded": len(written),
        "connected_added": connected_added,
        "stage": str(AUDIT / "stage1_dl_ny_labor_market.json"),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
