from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path

import pandas as pd

from archive.EnvGenerationSkills.skills.datacollect.scripts.base import BaseSkill
from archive.EnvGenerationSkills.skills.datacollect.scripts.http import HttpClient
from archive.EnvGenerationSkills.skills.datacollect.scripts.storage import save_csv, save_text

logger = logging.getLogger("datacollect.institution")

FDIC_BASE = "https://banks.data.fdic.gov/api"
EDGAR_XBRL = "https://data.sec.gov/api/xbrl/companyfacts"
EDGAR_BROWSE = "https://www.sec.gov/cgi-bin/browse-edgar"
SEC_HEADERS = {"User-Agent": "banking analysis research@example.org"}
BANK_PROFILE_YEARS = [2015, 2019, 2022, 2024]

TARGET_BANKS = [
    {"name": "JPMorgan Chase & Co.", "cik": "0000019617", "ticker": "JPM"},
    {"name": "Citigroup Inc.", "cik": "0000831001", "ticker": "C"},
    {"name": "The Goldman Sachs Group, Inc.", "cik": "0000886982", "ticker": "GS"},
    {"name": "Morgan Stanley", "cik": "0000895421", "ticker": "MS"},
    {"name": "New York Community Bancorp, Inc.", "cik": "0000910073", "ticker": "NYCB"},
    {
        "name": "Signature Bank",
        "ticker": "SBNY",
        "target_years": [2015, 2019, 2022],
        "skip_reason": "historical SEC identity is ambiguous; requires manual filer mapping",
    },
]

_HTML_BLOCK_RE = re.compile(r"<(?:script|style|noscript)[^>]*>.*?</(?:script|style|noscript)>", re.DOTALL | re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")
_INDEX_PERIOD_RE = re.compile(
    r'<div class="infoHead">Period of Report</div>\s*<div class="info">(?P<date>[^<]+)</div>',
    re.IGNORECASE,
)
_INDEX_PRIMARY_DOC_RE = re.compile(
    r"<tr[^>]*>\s*"
    r"<td[^>]*>\d+</td>\s*"
    r"<td[^>]*>.*?</td>\s*"
    r'<td[^>]*><a href="(?P<href>[^"]+)">[^<]+</a>.*?</td>\s*'
    r'<td[^>]*>(?P<doc_type>10-K(?:/A)?)</td>',
    re.DOTALL | re.IGNORECASE,
)
_SECTION_SPECS = {
    "risk_factors": {
        "title": "Risk Factors",
        "start_patterns": [
            r"\bitem\s+1a\b.{0,120}?risk factors",
            r"\brisk factors\b",
        ],
        "end_patterns": [
            r"\bitem\s+1b\b",
            r"\bunresolved staff comments\b",
            r"\bitem\s+2\b",
        ],
        "search_min": 2_000,
        "max_chars": 45_000,
    },
    "loan_portfolio": {
        "title": "Loan Portfolio",
        "start_patterns": [
            r"\bloan portfolio\b",
            r"\bloans held[- ]for[- ]investment\b",
            r"\btotal loans\b",
        ],
        "end_patterns": [
            r"\bcredit quality\b",
            r"\basset quality\b",
            r"\ballowance for credit losses\b",
            r"\bdeposits\b",
            r"\bmarket risk\b",
        ],
        "max_chars": 40_000,
    },
    "credit_quality": {
        "title": "Credit Quality",
        "start_patterns": [
            r"\bcredit quality\b",
            r"\basset quality\b",
            r"\ballowance for credit losses\b",
            r"\bnonperforming assets\b",
        ],
        "end_patterns": [
            r"\bmarket risk\b",
            r"\bliquidity risk\b",
            r"\bdeposits\b",
            r"\bitem\s+7a\b",
            r"\bitem\s+8\b",
        ],
        "max_chars": 40_000,
    },
}


class _HousingMortgageSkill(BaseSkill):
    scenario_id = "us_mortgage"


class FDICBankProfilesSkill(_HousingMortgageSkill):
    skill_id = "s04_fdic_bank_profiles"
    description = "FDIC BankFind: NY bank institutions/financials/branches/CRA ratings"
    priority = "P0"
    data_domain = "institution"
    output_slug = "fdic"

    async def fetch(self) -> None:
        state = self.skill_cfg.get("state", "NY")
        limit = self.skill_cfg.get("limit_per_request", 1000)

        async with HttpClient() as http:
            institutions: list[dict] = []
            offset = 0
            while True:
                params = {
                    "filters": f"STALP:{state} AND ACTIVE:1",
                    "fields": (
                        "REPDTE,NAME,CITY,STNAME,STALP,CERT,ASSET,DEP,LNLSNET,"
                        "NETINC,ROA,ROE,INTINC,NONII,EEFFR,LNLSDEPR,NCLNLSR,"
                        "RBCT1J,EQ,INTEXPY,REPDTE"
                    ),
                    "limit": limit,
                    "offset": offset,
                    "sort_by": "CERT",
                    "sort_order": "ASC",
                    "output": "json",
                }
                try:
                    data = await http.get_json(f"{FDIC_BASE}/institutions", params=params)
                    batch = data.get("data", [])
                    if not batch:
                        break
                    institutions.extend([row.get("data", row) for row in batch])
                    offset += len(batch)
                    self.logger.info("Fetched %d institutions so far", len(institutions))
                    if len(batch) < limit:
                        break
                except Exception as exc:
                    self.logger.warning("FDIC institutions fetch failed: %s", exc)
                    break

            if institutions:
                pd.DataFrame(institutions).to_csv(
                    self._raw_dir / "fdic_institutions_raw.csv",
                    index=False,
                )

            if institutions:
                certs = [str(item.get("CERT", "")) for item in institutions[:50]]
                fin_rows: list[dict] = []
                for cert in certs:
                    try:
                        params = {
                            "filters": f"REPDTE:[20150101 TO 20251231] AND CERT:{cert}",
                            "fields": "REPDTE,CERT,ASSET,DEP,LNLSNET,NETINC,EQ,NCLNLSR,LNLSDEPR",
                            "limit": 60,
                            "output": "json",
                        }
                        data = await http.get_json(f"{FDIC_BASE}/financials", params=params)
                        fin_rows.extend([row.get("data", row) for row in data.get("data", [])])
                    except Exception as exc:
                        self.logger.warning("Financials for CERT %s: %s", cert, exc)
                if fin_rows:
                    pd.DataFrame(fin_rows).to_csv(
                        self._raw_dir / "fdic_financials_raw.csv",
                        index=False,
                    )

            branches: list[dict] = []
            offset = 0
            while True:
                params = {
                    "filters": f"STALP:{state}",
                    "fields": "CERT,NAME,CITY,STALP,ZIPCODE,LATITUDE,LONGITUDE,ESTYMD,OFFICES",
                    "limit": limit,
                    "offset": offset,
                    "output": "json",
                }
                try:
                    data = await http.get_json(f"{FDIC_BASE}/branches", params=params)
                    batch = data.get("data", [])
                    if not batch:
                        break
                    branches.extend([row.get("data", row) for row in batch])
                    offset += len(batch)
                    if len(batch) < limit:
                        break
                except Exception as exc:
                    self.logger.warning("Branches fetch failed: %s", exc)
                    break
            if branches:
                pd.DataFrame(branches).to_csv(
                    self._raw_dir / "fdic_branches_raw.csv",
                    index=False,
                )

    async def transform(self) -> None:
        raw = self._raw_dir / "fdic_institutions_raw.csv"
        if raw.exists():
            df = pd.read_csv(raw, low_memory=False)
            numeric_cols = [
                "ASSET", "DEP", "LNLSNET", "NETINC", "ROA", "ROE", "INTINC", "NONII",
                "EEFFR", "LNLSDEPR", "NCLNLSR", "RBCT1J", "EQ",
            ]
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            save_csv(df, self._processed_dir / "fdic_institutions.csv")

        raw_fin = self._raw_dir / "fdic_financials_raw.csv"
        if raw_fin.exists():
            df_fin = pd.read_csv(raw_fin, low_memory=False)
            for col in ["ASSET", "DEP", "LNLSNET", "NETINC", "EQ", "NCLNLSR", "LNLSDEPR"]:
                if col in df_fin.columns:
                    df_fin[col] = pd.to_numeric(df_fin[col], errors="coerce")
            save_csv(df_fin, self._processed_dir / "fdic_financials_quarterly.csv")

        raw_br = self._raw_dir / "fdic_branches_raw.csv"
        if raw_br.exists():
            save_csv(pd.read_csv(raw_br, low_memory=False), self._processed_dir / "fdic_branches.csv")


def _normalize_cik(cik: str) -> str:
    return f"{int(str(cik)):010d}"


def _build_feed_url(cik: str) -> str:
    return f"{EDGAR_BROWSE}?action=getcompany&CIK={_normalize_cik(cik)}&type=10-K&owner=exclude&count=100&output=atom"


def _parse_feed(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    entries: list[dict] = []
    for entry in root.findall("{*}entry"):
        filing_date = entry.findtext("{*}content/{*}filing-date", default="")
        filing_href = entry.findtext("{*}content/{*}filing-href", default="")
        filing_type = entry.findtext("{*}content/{*}filing-type", default="")
        if not filing_date or not filing_href:
            continue
        filing_year = int(filing_date[:4]) if filing_date[:4].isdigit() else None
        entries.append({
            "filing_date": filing_date,
            "filing_year": filing_year,
            "index_url": filing_href,
            "filing_type": filing_type,
        })
    return entries


def _parse_filing_index(index_html: str) -> dict[str, str | int | None]:
    period_match = _INDEX_PERIOD_RE.search(index_html)
    report_date = period_match.group("date").strip() if period_match else ""
    report_year = int(report_date[:4]) if report_date[:4].isdigit() else None

    filing_url = ""
    filing_type = ""
    for match in _INDEX_PRIMARY_DOC_RE.finditer(index_html):
        filing_type = match.group("doc_type").upper()
        href = match.group("href")
        if href.startswith("/ix?doc="):
            href = href.split("/ix?doc=", 1)[1]
        filing_url = href if href.startswith("http") else f"https://www.sec.gov{href}"
        break

    return {
        "report_date": report_date,
        "report_year": report_year,
        "filing_url": filing_url,
        "filing_type": filing_type,
    }


def _html_to_text(html: str) -> str:
    body_match = re.search(r"<body[^>]*>(?P<body>.*)</body>", html, re.DOTALL | re.IGNORECASE)
    text = body_match.group("body") if body_match else html
    text = _HTML_BLOCK_RE.sub(" ", text)
    text = re.sub(r"</(p|div|tr|table|li|ul|ol|h[1-6]|section)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = _HTML_TAG_RE.sub(" ", text)
    text = unescape(text).replace("\xa0", " ")
    text = _WS_RE.sub(" ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = _MULTI_NL_RE.sub("\n\n", text)
    return text.strip()


def _find_anchor(text: str, patterns: list[str], *, start: int = 0, min_pos: int = 0) -> int:
    matches: list[int] = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if match.start() >= start:
                matches.append(match.start())
    if not matches:
        return -1
    matches = sorted(matches)
    for pos in matches:
        if pos >= min_pos:
            return pos
    return matches[1] if len(matches) > 1 else matches[0]


def _extract_window(
    text: str,
    *,
    start_patterns: list[str],
    end_patterns: list[str],
    search_min: int = 0,
    max_chars: int = 40_000,
) -> str:
    start = _find_anchor(text, start_patterns, min_pos=search_min)
    if start == -1:
        return ""
    end = _find_anchor(text, end_patterns, start=start + 200)
    if end == -1 or end <= start:
        end = min(len(text), start + max_chars)
    return text[start:end].strip()


def _extract_sections(filing_text: str) -> dict[str, str]:
    item7_start = _find_anchor(
        filing_text,
        [
            r"\bitem\s+7\b.{0,200}?management.?s discussion",
            r"\bmanagement.?s discussion and analysis\b",
        ],
        min_pos=max(len(filing_text) // 4, 5_000),
    )
    item7_end = _find_anchor(
        filing_text,
        [r"\bitem\s+7a\b", r"\bitem\s+8\b"],
        start=item7_start + 500 if item7_start != -1 else 0,
    )
    if item7_start != -1:
        mda_text = filing_text[item7_start:item7_end] if item7_end > item7_start else filing_text[item7_start:]
    else:
        mda_text = filing_text

    sections = {
        "risk_factors": _extract_window(filing_text, **_SECTION_SPECS["risk_factors"]),
        "loan_portfolio": _extract_window(
            mda_text,
            start_patterns=_SECTION_SPECS["loan_portfolio"]["start_patterns"],
            end_patterns=_SECTION_SPECS["loan_portfolio"]["end_patterns"],
            search_min=max(len(mda_text) // 10, 500),
            max_chars=_SECTION_SPECS["loan_portfolio"]["max_chars"],
        ),
        "credit_quality": _extract_window(
            mda_text,
            start_patterns=_SECTION_SPECS["credit_quality"]["start_patterns"],
            end_patterns=_SECTION_SPECS["credit_quality"]["end_patterns"],
            search_min=max(len(mda_text) // 10, 500),
            max_chars=_SECTION_SPECS["credit_quality"]["max_chars"],
        ),
    }
    return {name: text for name, text in sections.items() if text}


def _section_html(bank: dict, report_year: int, report_date: str, section_name: str, source_url: str, text: str) -> str:
    title = _SECTION_SPECS[section_name]["title"]
    heading = unescape(f"{bank['name']} - {report_year} {title}")
    body = unescape(text.strip()).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br />\n")
    return (
        "<!doctype html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "  <meta charset=\"utf-8\" />\n"
        f"  <title>{heading}</title>\n"
        "</head>\n"
        "<body>\n"
        f"  <h1>{heading}</h1>\n"
        "  <ul>\n"
        f"    <li><strong>Ticker:</strong> {bank['ticker']}</li>\n"
        f"    <li><strong>Report year:</strong> {report_year}</li>\n"
        f"    <li><strong>Period of report:</strong> {report_date}</li>\n"
        f"    <li><strong>Source:</strong> <a href=\"{source_url}\">{source_url}</a></li>\n"
        "  </ul>\n"
        "  <hr />\n"
        f"  <div>{body}</div>\n"
        "</body>\n"
        "</html>\n"
    )


class BankDeepProfileSkill(_HousingMortgageSkill):
    skill_id = "s05_bank_deep_profile"
    description = "SEC EDGAR XBRL + 10-K: deep financial profiles for 5-10 NY banks"
    priority = "P2"
    data_domain = "institution"
    output_slug = "bank_profiles"

    async def fetch(self) -> None:
        profiles_dir = self._raw_dir / "bank_profiles"
        profiles_dir.mkdir(parents=True, exist_ok=True)
        manifest_rows: list[dict] = []

        async with HttpClient() as http:
            for bank in TARGET_BANKS:
                bank_dir = profiles_dir / bank["ticker"]
                bank_dir.mkdir(parents=True, exist_ok=True)

                if bank.get("skip_reason") and not bank.get("cik"):
                    self.logger.warning("Skipping %s: %s", bank["ticker"], bank["skip_reason"])
                    continue

                cik = str(bank["cik"])
                xbrl_path = bank_dir / "xbrl_facts.json"
                if not xbrl_path.exists():
                    try:
                        resp = await http.get(f"{EDGAR_XBRL}/CIK{_normalize_cik(cik)}.json", headers=SEC_HEADERS)
                        xbrl_path.write_bytes(resp.content)
                    except Exception as exc:
                        self.logger.warning("XBRL %s: %s", bank["ticker"], exc)

                try:
                    feed_xml = await http.get_text(_build_feed_url(cik), headers=SEC_HEADERS)
                except Exception as exc:
                    self.logger.warning("10-K feed %s: %s", bank["ticker"], exc)
                    continue

                save_text(feed_xml, bank_dir / "filings_feed.xml")
                filings = _parse_feed(feed_xml)
                pending_years = set(bank.get("target_years", BANK_PROFILE_YEARS))
                self.logger.info("10-K feed %s: %d entries", bank["ticker"], len(filings))

                for filing in filings:
                    if not pending_years:
                        break
                    index_url = str(filing["index_url"])
                    try:
                        index_html = await http.get_text(index_url, headers=SEC_HEADERS)
                    except Exception as exc:
                        self.logger.warning("Filing index %s %s: %s", bank["ticker"], index_url, exc)
                        continue

                    filing_meta = _parse_filing_index(index_html)
                    report_year = filing_meta["report_year"]
                    filing_url = str(filing_meta["filing_url"] or "")
                    if report_year not in pending_years or not filing_url:
                        continue

                    year_dir = bank_dir / str(report_year)
                    year_dir.mkdir(parents=True, exist_ok=True)
                    save_text(index_html, year_dir / "filing_index.html")

                    try:
                        filing_html = await http.get_text(filing_url, headers=SEC_HEADERS)
                    except Exception as exc:
                        self.logger.warning("Filing doc %s %s: %s", bank["ticker"], filing_url, exc)
                        continue

                    save_text(filing_html, year_dir / "filing.html")

                    manifest_rows.append({
                        "ticker": bank["ticker"],
                        "bank_name": bank["name"],
                        "cik": cik,
                        "report_year": report_year,
                        "report_date": filing_meta["report_date"],
                        "filing_date": filing["filing_date"],
                        "filing_type": filing_meta["filing_type"] or filing["filing_type"],
                        "source_url": filing_url,
                    })
                    pending_years.discard(report_year)

                if pending_years:
                    self.logger.warning("Missing 10-K years for %s: %s", bank["ticker"], sorted(pending_years))

        if manifest_rows:
            save_csv(pd.DataFrame(manifest_rows).sort_values(["ticker", "report_year"]), self._raw_dir / "bank_filing_manifest.csv")

    async def transform(self) -> None:
        import shutil

        profiles_dir = self._raw_dir / "bank_profiles"
        proc_profiles = self._processed_dir / "profiles"
        if proc_profiles.exists():
            shutil.rmtree(proc_profiles)
        proc_profiles.mkdir(parents=True, exist_ok=True)
        financials_rows: list[dict] = []
        manifest_df = pd.DataFrame()
        manifest = self._raw_dir / "bank_filing_manifest.csv"
        if manifest.exists():
            manifest_df = pd.read_csv(manifest, low_memory=False)

        for bank in TARGET_BANKS:
            bank_dir = profiles_dir / bank["ticker"]
            if not bank_dir.exists():
                continue

            if not manifest_df.empty:
                bank_rows = manifest_df.loc[manifest_df["ticker"] == bank["ticker"]].copy()
                for _, row in bank_rows.iterrows():
                    report_year = str(int(row["report_year"]))
                    filing_date = str(row["filing_date"])
                    filing_year = filing_date[:4]
                    filing_month = filing_date[:7]
                    src_path = bank_dir / report_year / "filing.html"
                    if not src_path.exists() or len(filing_month) != 7:
                        continue
                    dst_path = proc_profiles / bank["ticker"] / filing_year / f"{filing_month}.html"
                    dst_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_path, dst_path)

            xbrl_path = bank_dir / "xbrl_facts.json"
            if not xbrl_path.exists():
                continue
            try:
                facts = json.loads(xbrl_path.read_text())
                us_gaap = facts.get("facts", {}).get("us-gaap", {})
                metrics = {
                    "ticker": bank["ticker"],
                    "name": bank["name"],
                    "cik": bank["cik"],
                }
                for concept, label in [
                    ("Assets", "total_assets"),
                    ("Liabilities", "total_liabilities"),
                    ("StockholdersEquity", "equity"),
                    ("NetIncomeLoss", "net_income"),
                    ("InterestAndFeeIncomeLoansAndLeases", "interest_income_loans"),
                ]:
                    units = us_gaap.get(concept, {}).get("units", {}).get("USD", [])
                    annual = [unit for unit in units if unit.get("form") == "10-K"]
                    if annual:
                        latest = sorted(annual, key=lambda item: item.get("end", ""))[-1]
                        metrics[label] = latest.get("val")
                        metrics[f"{label}_date"] = latest.get("end")
                financials_rows.append(metrics)
            except Exception as exc:
                self.logger.warning("XBRL parse %s: %s", bank["ticker"], exc)

        if financials_rows:
            save_csv(pd.DataFrame(financials_rows), self._processed_dir / "sec_bank_financials.csv")

        if manifest.exists():
            save_csv(pd.read_csv(manifest, low_memory=False), self._processed_dir / manifest.name)


__all__ = [
    "BankDeepProfileSkill",
    "FDICBankProfilesSkill",
]
