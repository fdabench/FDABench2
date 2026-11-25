from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd

from archive.EnvGenerationSkills.skills.datacollect.scripts.base import BaseSkill
from archive.EnvGenerationSkills.skills.datacollect.scripts.crawl import CrawlClient
from archive.EnvGenerationSkills.skills.datacollect.scripts.http import HttpClient
from archive.EnvGenerationSkills.skills.datacollect.scripts.storage import save_csv, save_text

logger = logging.getLogger("datacollect.regulation")

FED_BASE = "https://www.federalreserve.gov"
CFPB_ENFORCEMENT_URL = "https://www.consumerfinance.gov/enforcement/actions/"

REGULATORY_SOURCES = [
    {
        "name": "cfpb_regulations",
        "url": "https://www.consumerfinance.gov/rules-policy/regulations/",
        "description": "CFPB Regulations (Dodd-Frank Title X)",
    },
    {
        "name": "occ_handbook_credit",
        "url": "https://www.occ.gov/publications-and-resources/publications/comptrollers-handbook/index-comptrollers-handbook.html",
        "description": "OCC Comptroller's Handbook",
    },
    {
        "name": "cra_regulation",
        "url": "https://www.federalreserve.gov/communitydev/cra_about.htm",
        "description": "CRA Regulation & About",
    },
    {
        "name": "ecoa_fair_lending",
        "url": "https://www.consumerfinance.gov/rules-policy/regulations/1002/",
        "description": "Regulation B (ECOA)",
    },
    {
        "name": "dfs_ny_regulations",
        "url": "https://www.dfs.ny.gov/rules_and_regs",
        "description": "NY DFS Regulations",
    },
]

POLITICAL_EVENTS_SEED = [
    {"date": "2010-07-21", "category": "legislation", "event": "Dodd-Frank Act signed", "impact": "Major financial regulation overhaul, created CFPB"},
    {"date": "2015-01-01", "category": "regulation", "event": "QM/ATR Rule effective", "impact": "Ability-to-repay requirements for mortgages"},
    {"date": "2017-06-08", "category": "legislation", "event": "CHOICE Act passed House", "impact": "Proposed rollback of Dodd-Frank provisions"},
    {"date": "2018-05-24", "category": "legislation", "event": "Economic Growth Act signed", "impact": "Raised SIFI threshold to $250B, reduced reporting for community banks"},
    {"date": "2020-03-15", "category": "crisis", "event": "Fed cuts rates to zero (COVID)", "impact": "Emergency rate cut, forbearance programs activated"},
    {"date": "2022-03-16", "category": "policy", "event": "Fed begins rate hike cycle", "impact": "First hike since 2018, 25bps; 11 hikes through 2023"},
    {"date": "2023-03-10", "category": "crisis", "event": "Silicon Valley Bank failure", "impact": "FDIC takeover, systemic risk exception invoked"},
    {"date": "2023-03-12", "category": "crisis", "event": "Signature Bank failure (NY)", "impact": "Second-largest US bank failure, crypto-related"},
    {"date": "2025-01-20", "category": "regulation", "event": "CFPB authority under dispute", "impact": "New administration challenge to CFPB independence"},
]

SEED_EVENTS = [
    {"date": "2008-09-15", "category": "financial_crisis", "event": "Lehman Brothers bankruptcy", "impact_description": "Triggered global financial crisis, credit markets froze", "affected_sectors": "banking,real_estate,consumer_credit"},
    {"date": "2009-01-01", "category": "financial_crisis", "event": "US housing market bottom", "impact_description": "Home prices fell 33% from peak, millions underwater", "affected_sectors": "real_estate,mortgage,consumer"},
    {"date": "2020-03-01", "category": "public_health", "event": "COVID-19 national emergency", "impact_description": "Lockdowns triggered unemployment spike to 14.7%", "affected_sectors": "all"},
    {"date": "2020-03-27", "category": "public_health", "event": "CARES Act signed", "impact_description": "Mortgage forbearance programs, eviction moratorium", "affected_sectors": "mortgage,rental,consumer_credit"},
    {"date": "2021-09-01", "category": "public_health", "event": "Federal eviction moratorium ends", "impact_description": "Housing market pressure resumes", "affected_sectors": "real_estate,rental"},
    {"date": "2022-02-24", "category": "geopolitical", "event": "Russia invades Ukraine", "impact_description": "Energy/food price spike, supply chain disruption", "affected_sectors": "energy,agriculture,manufacturing"},
    {"date": "2022-03-16", "category": "policy_shift", "event": "Fed rate hike cycle begins", "impact_description": "25bps first hike; mortgage rates double in 12 months", "affected_sectors": "mortgage,real_estate,consumer_credit"},
    {"date": "2022-11-01", "category": "industry_shock", "event": "Tech layoffs begin", "impact_description": "Major tech firms cut 10-20% workforce", "affected_sectors": "technology,consumer"},
    {"date": "2023-03-10", "category": "financial_crisis", "event": "SVB failure", "impact_description": "Run on tech-focused bank; FDIC takeover", "affected_sectors": "banking,technology,startup"},
    {"date": "2023-03-12", "category": "financial_crisis", "event": "Signature Bank (NY) failure", "impact_description": "Crypto-linked NY bank closed by DFS/FDIC", "affected_sectors": "banking,crypto,real_estate"},
    {"date": "2012-10-29", "category": "natural_disaster", "event": "Hurricane Sandy", "impact_description": "~$65B damage; NY/NJ flooding, property damage", "affected_sectors": "real_estate,insurance,retail"},
    {"date": "2025-01-01", "category": "policy_shift", "event": "CFPB authority challenge", "impact_description": "New administration dispute over CFPB enforcement power", "affected_sectors": "banking,consumer_finance,mortgage"},
]


class _HousingMortgageSkill(BaseSkill):
    scenario_id = "us_mortgage"


FOMC_HISTORICAL_CUTOFF = 2021


def _normalize_fomc_name(stem: str, suffix: str) -> str | None:
    match = re.search(r"(\d{8})", stem)
    if not match:
        return None
    return f"fomc_minutes_{match.group(1)}{suffix}"


class FedPolicyFOMCSkill(_HousingMortgageSkill):
    skill_id = "s07_fed_policy_fomc"
    description = "Fed.gov: FOMC minutes + Fed speeches markdown"
    priority = "P1"
    data_domain = "environment"
    output_slug = "policy"

    async def fetch(self) -> None:
        start_year = int(self.skill_cfg.get("start_year", 2015))
        end_year = int(self.skill_cfg.get("end_year", 2026))
        fomc_dir = self._raw_dir / "fomc_text"
        fomc_dir.mkdir(parents=True, exist_ok=True)

        self._migrate_legacy_names(fomc_dir)

        fomc_schema = {
            "baseSelector": "a[href*='fomcminutes']",
            "fields": [
                {"name": "title", "type": "text", "selector": ""},
                {"name": "href", "type": "attribute", "attribute": "href"},
            ],
        }

        all_rows: list[dict] = []
        async with CrawlClient() as crawl:
            rows = await crawl.crawl_css(f"{FED_BASE}/monetarypolicy/fomccalendars.htm", fomc_schema)
            self.logger.info("fomccalendars.htm: %d links", len(rows))
            all_rows.extend(rows)

            for year in range(start_year, FOMC_HISTORICAL_CUTOFF):
                url = f"{FED_BASE}/monetarypolicy/fomchistorical{year}.htm"
                try:
                    rows = await crawl.crawl_css(url, fomc_schema)
                    self.logger.info("historical %d: %d links", year, len(rows))
                    all_rows.extend(rows)
                except Exception as exc:
                    self.logger.warning("historical %d failed: %s", year, exc)

            seen: set[str] = set()
            minutes_records: list[dict] = []
            for row in all_rows:
                href = row.get("href", "")
                if not href or "fomcminutes" not in href.lower():
                    continue
                url = urljoin(FED_BASE, href)
                if url in seen:
                    continue
                seen.add(url)

                date_match = re.search(r"fomcminutes(\d{8})", href.lower())
                if not date_match:
                    continue
                date_str = date_match.group(1)
                year = int(date_str[:4])
                if year < start_year or year > end_year:
                    continue

                is_pdf = href.lower().endswith(".pdf")
                out_name = f"fomc_minutes_{date_str}.{'pdf' if is_pdf else 'md'}"
                out_path = fomc_dir / out_name
                if out_path.exists():
                    minutes_records.append({"url": url, "title": row.get("title", ""), "date": date_str, "year": year})
                    continue

                try:
                    if is_pdf:
                        async with HttpClient() as http:
                            resp = await http.get(url)
                            out_path.write_bytes(resp.content)
                    else:
                        md = await crawl.crawl_markdown(url)
                        if md:
                            save_text(md, out_path)
                except Exception as exc:
                    self.logger.warning("download failed %s: %s", out_name, exc)
                    continue

                minutes_records.append({"url": url, "title": row.get("title", ""), "date": date_str, "year": year})

        pd.DataFrame(minutes_records).to_csv(self._raw_dir / "fomc_minutes_index.csv", index=False)

    def _migrate_legacy_names(self, fomc_dir: Path) -> None:
        for path in fomc_dir.glob("*"):
            if path.suffix not in (".pdf", ".md"):
                continue
            if path.stem.startswith("fomc_minutes_"):
                continue
            normalized = _normalize_fomc_name(path.stem, path.suffix)
            if normalized and not (fomc_dir / normalized).exists():
                path.rename(fomc_dir / normalized)

    async def transform(self) -> None:
        import shutil

        fomc_dst = self._processed_dir / "fomc_text"
        fomc_dst.mkdir(parents=True, exist_ok=True)

        for path in (self._raw_dir / "fomc_text").glob("*"):
            if path.suffix not in (".pdf", ".md"):
                continue
            if path.stem.startswith("fomc_minutes_"):
                out_name = path.name
            else:
                out_name = _normalize_fomc_name(path.stem, path.suffix) or path.name
            shutil.copy(path, fomc_dst / out_name)

        for legacy in list(fomc_dst.glob("fomcminutes*.pdf")) + list(fomc_dst.glob("fomcminutes*.md")):
            normalized = _normalize_fomc_name(legacy.stem, legacy.suffix)
            if normalized and not (fomc_dst / normalized).exists():
                legacy.rename(fomc_dst / normalized)
            elif normalized:
                legacy.unlink()

        raw_index = self._raw_dir / "fomc_minutes_index.csv"
        if raw_index.exists():
            save_csv(pd.read_csv(raw_index), self._processed_dir / "fomc_minutes.csv")


class RegulatoryPoliticalSkill(_HousingMortgageSkill):
    skill_id = "s08_regulatory_political"
    description = "Regulatory docs + political events timeline (crawl4ai + curated)"
    priority = "P1"
    data_domain = "environment"
    output_slug = "regulation"

    async def fetch(self) -> None:
        reg_dir = self._raw_dir / "regulatory_docs"
        ny_dir = self._raw_dir / "ny_regulations"
        reg_dir.mkdir(parents=True, exist_ok=True)
        ny_dir.mkdir(parents=True, exist_ok=True)

        async with CrawlClient() as crawl:
            for source in REGULATORY_SOURCES:
                out_dir = ny_dir if "ny" in source["name"] or "dfs" in source["name"] else reg_dir
                out_path = out_dir / f"{source['name']}.md"
                if out_path.exists():
                    continue
                md = await crawl.crawl_markdown(source["url"])
                if md:
                    header = f"# {source['description']}\n\nSource: {source['url']}\n\n---\n\n"
                    save_text(header + md, out_path)
                    self.logger.info("Saved %s (%d chars)", source["name"], len(md))

        pd.DataFrame(POLITICAL_EVENTS_SEED).to_csv(self._raw_dir / "political_events_seed.csv", index=False)

    async def transform(self) -> None:
        import shutil

        reg_proc = self._processed_dir / "regulatory_docs"
        ny_proc = self._processed_dir / "ny_regulations"
        reg_proc.mkdir(parents=True, exist_ok=True)
        ny_proc.mkdir(parents=True, exist_ok=True)

        for md in (self._raw_dir / "regulatory_docs").glob("*.md"):
            shutil.copy(md, reg_proc / md.name)
        for md in (self._raw_dir / "ny_regulations").glob("*.md"):
            shutil.copy(md, ny_proc / md.name)

        seed = self._raw_dir / "political_events_seed.csv"
        if seed.exists():
            save_csv(pd.read_csv(seed), self._processed_dir / "political_events_timeline.csv")


FEMA_API_BASE = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
RESEARCH_PUBLICATIONS = [
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2015,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2015Q4.pdf",
        "filename": "nyfed_household_debt_credit_2015q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2016,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2016Q4.pdf",
        "filename": "nyfed_household_debt_credit_2016q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2017,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2017Q4.pdf",
        "filename": "nyfed_household_debt_credit_2017q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2018,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2018Q4.pdf",
        "filename": "nyfed_household_debt_credit_2018q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2019,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2019Q4.pdf",
        "filename": "nyfed_household_debt_credit_2019q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2020,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2020Q4.pdf",
        "filename": "nyfed_household_debt_credit_2020q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2021,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2021Q4.pdf",
        "filename": "nyfed_household_debt_credit_2021q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2022,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2022Q4.pdf",
        "filename": "nyfed_household_debt_credit_2022q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2023,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2023Q4.pdf",
        "filename": "nyfed_household_debt_credit_2023q4.pdf",
    },
    {
        "series": "NY Fed Household Debt and Credit Report",
        "year": 2024,
        "url": "https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/pdf/HHDC_2024Q4.pdf",
        "filename": "nyfed_household_debt_credit_2024q4.pdf",
    },
    {
        "series": "CFPB Mortgage Market Activity and Trends",
        "year": 2021,
        "url": "https://files.consumerfinance.gov/f/documents/cfpb_data-point-mortgage-market-activity-trends_report_2022-09.pdf",
        "filename": "cfpb_2021_mortgage_market_activity_trends.pdf",
        "page_url": "https://www.consumerfinance.gov/data-research/research-reports/data-point-2021-mortgage-market-activity-trends/",
        "html_filename": "cfpb_2021_mortgage_market_activity_trends.html",
        "page_pdf_filename": "cfpb_2021_mortgage_market_activity_trends_page.pdf",
    },
    {
        "series": "CFPB Mortgage Market Activity and Trends",
        "year": 2022,
        "url": "https://files.consumerfinance.gov/f/documents/cfpb_data-point-mortgage-market-activity-trends_report_2023-09.pdf",
        "filename": "cfpb_2022_mortgage_market_activity_trends.pdf",
        "page_url": "https://www.consumerfinance.gov/data-research/research-reports/data-point-2022-mortgage-market-activity-trends/",
        "html_filename": "cfpb_2022_mortgage_market_activity_trends.html",
        "page_pdf_filename": "cfpb_2022_mortgage_market_activity_trends_page.pdf",
    },
]

CHROMIUM_CANDIDATES = ["/snap/bin/chromium", "chromium", "google-chrome", "chromium-browser"]


def _slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text.lower())
    text = re.sub(r"[\s_-]+", "-", text).strip("-")
    return text[:80]


def _fema_markdown(disaster_num: int, rows: list[dict]) -> tuple[str, str]:
    first = rows[0]
    title = first.get("declarationTitle") or f"FEMA Disaster {disaster_num}"
    declaration = first.get("femaDeclarationString") or f"FEMA-{disaster_num}"
    decl_type = first.get("declarationType") or ""
    incident_type = first.get("incidentType") or ""
    decl_date = (first.get("declarationDate") or "")[:10]
    begin_date = (first.get("incidentBeginDate") or "")[:10]
    end_date = (first.get("incidentEndDate") or "")[:10]

    counties = sorted({row.get("designatedArea", "").strip() for row in rows if row.get("designatedArea")})
    programs = []
    for flag, label in [("iaProgramDeclared", "Individual Assistance"),
                        ("paProgramDeclared", "Public Assistance"),
                        ("hmProgramDeclared", "Hazard Mitigation"),
                        ("ihProgramDeclared", "Individual/Household")]:
        if any(row.get(flag) for row in rows):
            programs.append(label)

    body = [
        f"# {title}",
        "",
        f"- Disaster number: **{disaster_num}**",
        f"- FEMA declaration: `{declaration}`",
        f"- Declaration type: {decl_type} ({incident_type})" if decl_type or incident_type else "",
        f"- Declaration date: {decl_date}" if decl_date else "",
        f"- Incident period: {begin_date} to {end_date}" if begin_date or end_date else "",
        f"- State: NY",
        f"- Affected counties ({len(counties)}): {', '.join(counties)}" if counties else "",
        f"- Assistance programs: {', '.join(programs)}" if programs else "",
        f"- Source: https://www.fema.gov/disaster/{disaster_num}",
        "",
    ]
    return (f"fema-{disaster_num}.md", "\n".join(line for line in body if line is not None).rstrip() + "\n")


def _seed_event_markdown(event: dict) -> tuple[str, str]:
    date = str(event.get("date", ""))[:10]
    slug = f"{date}-{_slugify(event.get('event', 'event'))}"
    body = [
        f"# {event.get('event', 'Untitled event')}",
        "",
        f"- Date: {date}",
        f"- Category: {event.get('category', '')}",
        f"- Impact: {event.get('impact_description', '')}",
        f"- Affected sectors: {event.get('affected_sectors', '')}",
        "",
        "## Notes",
        "",
        "This is a curated event entry. See external news or Fed/CFPB/SEC sources in the scenario for contemporaneous detail.",
        "",
    ]
    return (f"{slug}.md", "\n".join(body))


class NewsEventsSkill(_HousingMortgageSkill):
    skill_id = "s09_news_events"
    description = "Major events timeline: crises/disasters/policy shifts (curated + FEMA API)"
    priority = "P2"
    data_domain = "environment"
    output_slug = "events"

    async def fetch(self) -> None:
        from urllib.parse import quote as _q

        start_year = int(self.skill_cfg.get("start_year", 2015))
        fema_dir = self._raw_dir / "event_details" / "fema"
        seed_dir = self._raw_dir / "event_details" / "seed"
        fema_dir.mkdir(parents=True, exist_ok=True)
        seed_dir.mkdir(parents=True, exist_ok=True)

        pd.DataFrame(SEED_EVENTS).to_csv(self._raw_dir / "events_seed.csv", index=False)

        for event in SEED_EVENTS:
            fname, content = _seed_event_markdown(event)
            save_text(content, seed_dir / fname)

        fema_url = (
            f"{FEMA_API_BASE}"
            f"?%24filter=" + _q(f"state eq 'NY' and declarationDate ge '{start_year}-01-01T00:00:00.000Z'")
            + "&%24top=5000&%24orderby=" + _q("declarationDate desc")
        )
        async with HttpClient() as http:
            try:
                data = await http.get_json(fema_url)
                records = data.get("DisasterDeclarationsSummaries", [])
                self.logger.info("FEMA NY rows since %d: %d", start_year, len(records))
                if records:
                    pd.DataFrame(records).to_csv(
                        self._raw_dir / "fema_ny_disasters.csv", index=False
                    )
                    grouped: dict[int, list[dict]] = {}
                    for row in records:
                        dn = row.get("disasterNumber")
                        if dn is None:
                            continue
                        grouped.setdefault(int(dn), []).append(row)
                    for disaster_num, rows in grouped.items():
                        fname, content = _fema_markdown(disaster_num, rows)
                        save_text(content, fema_dir / fname)
                    self.logger.info("FEMA disasters (unique): %d", len(grouped))
            except Exception as exc:
                self.logger.warning("FEMA fetch failed: %s", exc)

    async def transform(self) -> None:
        import shutil

        for subdir in ("fema", "seed"):
            src = self._raw_dir / "event_details" / subdir
            dst = self._processed_dir / "event_details" / subdir
            dst.mkdir(parents=True, exist_ok=True)
            for md in src.glob("*.md"):
                shutil.copy(md, dst / md.name)

        seed_csv = self._raw_dir / "events_seed.csv"
        combined = pd.DataFrame()
        if seed_csv.exists():
            combined = pd.read_csv(seed_csv)
            combined["date"] = pd.to_datetime(combined["date"], errors="coerce")

        fema_csv = self._raw_dir / "fema_ny_disasters.csv"
        if fema_csv.exists():
            fema = pd.read_csv(fema_csv)
            if "declarationDate" in fema.columns:
                fema_events = pd.DataFrame({
                    "date": pd.to_datetime(fema["declarationDate"], errors="coerce", utc=True).dt.tz_convert(None),
                    "category": "natural_disaster",
                    "event": fema.get("declarationTitle", fema.get("incidentType", "")).fillna(""),
                    "impact_description": fema.get("incidentType", "").fillna("") + " in NY",
                    "affected_sectors": "real_estate,insurance",
                }).drop_duplicates(subset=["date", "event"])
                combined = pd.concat([combined, fema_events], ignore_index=True)

        if not combined.empty:
            combined["date"] = pd.to_datetime(combined["date"], errors="coerce")
            combined = combined.dropna(subset=["date"]).sort_values("date")
            save_csv(combined, self._processed_dir / "major_events_timeline.csv")


class ResearchPublicationsSkill(_HousingMortgageSkill):
    skill_id = "s15_research_publications"
    description = "Curated raw research PDFs (NY Fed, CFPB)"
    priority = "P2"
    data_domain = "environment"
    output_slug = "research"

    async def fetch(self) -> None:
        pdf_dir = self._raw_dir / "pdfs"
        html_dir = self._raw_dir / "html"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        html_dir.mkdir(parents=True, exist_ok=True)
        manifest_rows: list[dict] = []

        async with HttpClient() as http:
            for doc in RESEARCH_PUBLICATIONS:
                out_path = pdf_dir / doc["filename"]
                if not out_path.exists():
                    downloaded = False
                    if "consumerfinance.gov" in doc["url"]:
                        downloaded = self._download_with_curl(doc["url"], out_path)
                    if not downloaded:
                        try:
                            resp = await http.get(doc["url"])
                        except Exception as exc:
                            self.logger.warning("Research PDF %s: %s", doc["filename"], exc)
                            await self._save_page_fallback(http, doc, html_dir=html_dir, pdf_dir=pdf_dir)
                        else:
                            if "pdf" not in resp.headers.get("Content-Type", "").lower():
                                self.logger.warning("Skipping non-PDF response for %s", doc["filename"])
                                await self._save_page_fallback(http, doc, html_dir=html_dir, pdf_dir=pdf_dir)
                            else:
                                out_path.write_bytes(resp.content)
                manifest_rows.append(doc)

        if manifest_rows:
            save_csv(pd.DataFrame(manifest_rows).sort_values(["series", "year"]), self._raw_dir / "research_manifest.csv")

    async def transform(self) -> None:
        pdf_dir = self._raw_dir / "pdfs"
        if pdf_dir.exists():
            for pdf_path in pdf_dir.glob("*.pdf"):
                shutil.copy2(pdf_path, self._processed_dir / pdf_path.name)

        html_dir = self._raw_dir / "html"
        if html_dir.exists():
            for html_path in html_dir.glob("*.html"):
                shutil.copy2(html_path, self._processed_dir / html_path.name)

        manifest = self._raw_dir / "research_manifest.csv"
        if manifest.exists():
            save_csv(pd.read_csv(manifest, low_memory=False), self._processed_dir / manifest.name)

    async def _save_page_fallback(self, http: HttpClient, doc: dict, *, html_dir: Path, pdf_dir: Path) -> None:
        page_url = doc.get("page_url")
        html_filename = doc.get("html_filename")
        page_pdf_filename = doc.get("page_pdf_filename")
        if not page_url or not html_filename:
            return

        html_path = html_dir / html_filename
        if not html_path.exists():
            html = self._download_text_with_curl(page_url) if "consumerfinance.gov" in page_url else ""
            if not html:
                try:
                    html = await http.get_text(page_url)
                except Exception as exc:
                    self.logger.warning("Research page fallback %s: %s", page_url, exc)
                    return
            save_text(html, html_path)

        if page_pdf_filename:
            page_pdf_path = pdf_dir / page_pdf_filename
            if not page_pdf_path.exists():
                self._print_page_pdf(page_url, page_pdf_path)

    def _print_page_pdf(self, page_url: str, output_path: Path) -> None:
        chromium = self._find_chromium()
        if not chromium:
            self.logger.warning("Chromium not found; skipping page PDF for %s", page_url)
            return
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            chromium,
            "--headless",
            "--disable-gpu",
            "--no-sandbox",
            f"--print-to-pdf={output_path}",
            page_url,
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180)
        except Exception as exc:
            self.logger.warning("Chromium page PDF failed for %s: %s", page_url, exc)

    def _find_chromium(self) -> str | None:
        for candidate in CHROMIUM_CANDIDATES:
            if candidate.startswith("/") and Path(candidate).exists():
                return candidate
            found = shutil.which(candidate)
            if found:
                return found
        return None

    def _find_curl(self) -> str | None:
        return shutil.which("curl")

    def _download_with_curl(self, url: str, output_path: Path) -> bool:
        curl = self._find_curl()
        if not curl:
            return False
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [curl, "-L", "--max-time", "300", "-o", str(output_path), url]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=360)
        except Exception as exc:
            self.logger.warning("curl download failed for %s: %s", url, exc)
            return False
        return output_path.exists() and output_path.stat().st_size > 0

    def _download_text_with_curl(self, url: str) -> str:
        curl = self._find_curl()
        if not curl:
            return ""
        cmd = [curl, "-L", "--max-time", "300", url]
        try:
            result = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=360)
        except Exception as exc:
            self.logger.warning("curl html fetch failed for %s: %s", url, exc)
            return ""
        return result.stdout


__all__ = [
    "FedPolicyFOMCSkill",
    "NewsEventsSkill",
    "ResearchPublicationsSkill",
    "RegulatoryPoliticalSkill",
]
