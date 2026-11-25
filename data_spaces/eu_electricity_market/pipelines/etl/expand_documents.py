from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    log_bootstrap,
    record_slice,
    sha16,
    write_bytes_atomic,
)

LAYER = "regulation"
DOCS_ROOT = SCENARIO_ROOT / "output" / "documents" / LAYER


EXTRA_URLS: list[tuple[str, str, str]] = [
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "https://op.europa.eu/en/publication-detail/-/publication/13e0e83f-d6c6-11e2-bfa7-01aa75ed71a1"),
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "https://eur-lex.europa.eu/eli/reg/2013/543/oj/eng/pdfa1a"),
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "https://eur-lex.europa.eu/eli/reg/2013/543/oj/eng/pdf"),
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "https://eur-lex.europa.eu/eli/reg/2018/732/oj/eng/pdf"),
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "https://eur-lex.europa.eu/legal-content/EN/AUTO/?uri=CELEX:32013R0543"),
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "http://data.europa.eu/eli/reg/2013/543/oj"),
    ("eu_regulation_543_2013", "eu_regulation_543_2013",
     "https://web.archive.org/web/2024/https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32013R0543"),

    ("acer_market_monitoring", "acer",
     "https://www.acer.europa.eu/sites/default/files/documents/Publications/ACER_2024_Market_Monitoring_Report.pdf"),
    ("acer_market_monitoring", "acer",
     "https://acer.europa.eu/sites/default/files/documents/Publications/ACER_2024_Wholesale_MMR.pdf"),
    ("acer_market_monitoring", "acer",
     "https://www.acer.europa.eu/sites/default/files/documents/Publications/ACER_2023_Market_Monitoring_Report.pdf"),
    ("acer_market_monitoring", "acer",
     "https://www.acer.europa.eu/sites/default/files/documents/Publications/MMR_2023_Electricity_Wholesale.pdf"),
    ("acer_market_monitoring", "acer",
     "https://www.acer.europa.eu/electricity/market-monitoring-report/electricity-wholesale-markets"),
    ("acer_market_monitoring", "acer",
     "https://www.acer.europa.eu/news/acer-publishes-2024-mmr-electricity-wholesale-markets"),
    ("acer_market_monitoring", "acer",
     "https://www.acer.europa.eu/electricity/policy/opinions"),

    ("entsoe_methodology", "entsoe",
     "https://eepublicdownloads.entsoe.eu/clean-documents/Publications/ENTSOE_Detailed_Data_Description_v3.pdf"),
    ("entsoe_methodology", "entsoe",
     "https://eepublicdownloads.entsoe.eu/clean-documents/EDI/Library/IG/Transparency_Implementation_Guide.pdf"),
    ("entsoe_methodology", "entsoe",
     "https://eepublicdownloads.entsoe.eu/clean-documents/Publications/ENTSOE/2024/ENTSO-E_Annual_Report_2024.pdf"),
    ("entsoe_methodology", "entsoe",
     "https://www.entsoe.eu/news/2025/06/04/iberian-peninsula-blackout-preliminary-findings/"),
    ("entsoe_methodology", "entsoe",
     "https://www.entsoe.eu/news/2025/06/25/iberian-peninsula-blackout-interim-report/"),
    ("entsoe_methodology", "entsoe",
     "https://www.entsoe.eu/news/"),

    ("iberian_mechanism", "iberian_mechanism",
     "https://commission.europa.eu/news/iberian-exception-2023-05-23_en"),
    ("iberian_mechanism", "iberian_mechanism",
     "https://www.miteco.gob.es/es/prensa/notas-prensa.html"),
    ("iberian_mechanism", "iberian_mechanism",
     "https://eur-lex.europa.eu/eli/dec_impl/2022/1370/oj/eng/pdf"),

    ("national_regulators", "national/ree",
     "https://www.ree.es/en"),
    ("national_regulators", "national/ree",
     "https://www.ree.es/en/press-office"),
    ("national_regulators", "national/ree",
     "https://www.ree.es/sites/default/files/2025-06/REE_REN_Preliminary_Report_2025-04-28.pdf"),
    ("national_regulators", "national/ree",
     "https://www.ree.es/en/news/2025/06/04/preliminary-report-april-28-blackout"),
    ("national_regulators", "national/ree",
     "https://www.ree.es/en/datos/balance/balance-electrico"),

    ("national_regulators", "national/rte",
     "https://www.rte-france.com/en"),
    ("national_regulators", "national/rte",
     "https://www.rte-france.com/en/news"),
    ("national_regulators", "national/rte",
     "https://www.services-rte.com/en/view-data-published-by-rte/customers-consumption.html"),
    ("national_regulators", "national/rte",
     "https://www.rte-france.com/en/electricity-monitoring-reports"),

    ("national_regulators", "national/tennet",
     "https://www.tennet.eu/news"),
    ("national_regulators", "national/tennet",
     "https://www.tennet.eu/markets/marketreports"),

    ("national_regulators", "national/terna",
     "https://www.terna.it/en"),
    ("national_regulators", "national/terna",
     "https://www.terna.it/en/electric-system/transparency-report"),

    ("national_regulators", "national/bnetza",
     "https://www.bundesnetzagentur.de/EN/Areas/Energy/Companies/MonitoringEnergyMarket/start.html"),
    ("national_regulators", "national/bnetza",
     "https://www.bundesnetzagentur.de/SharedDocs/Mediathek/Berichte/2024/Monitoringbericht2024.pdf"),
    ("national_regulators", "national/bnetza",
     "https://www.bundesnetzagentur.de/EN/Areas/Energy/Consumers/PricesAndBills/PowerExchange/start.html"),
    ("national_regulators", "national/bnetza",
     "https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/EN/2024/20241108_Strompreis.html"),
    ("national_regulators", "national/bnetza",
     "https://www.smard.de/en/marktdaten"),
    ("national_regulators", "national/bnetza",
     "https://www.smard.de/en/wiki-article/5910/5980"),

    ("national_regulators", "national/cre",
     "https://www.cre.fr/en/"),
    ("national_regulators", "national/cre",
     "https://www.cre.fr/en/electricity/wholesale-electricity-market"),
    ("national_regulators", "national/cre",
     "https://www.cre.fr/Documents/Publications/Rapports-thematiques"),
    ("national_regulators", "national/cre",
     "https://www.cre.fr/en/publications/observatoires"),

    ("national_regulators", "national/ofgem",
     "https://www.ofgem.gov.uk/publications-library?keyword=&publication_type%5B0%5D=4214"),
    ("national_regulators", "national/ofgem",
     "https://www.ofgem.gov.uk/publications/state-energy-market-2024"),
    ("national_regulators", "national/ofgem",
     "https://www.ofgem.gov.uk/publications/wholesale-energy-markets-2024-2025"),

    ("national_regulators", "national/cnmc",
     "https://www.cnmc.es/en/ambitos-de-actuacion/energia"),
    ("national_regulators", "national/cnmc",
     "https://www.cnmc.es/listado/202203_estadisticas_mensuales_electricidad/block/250"),
    ("national_regulators", "national/cnmc",
     "https://www.cnmc.es/sala-de-prensa/notas-de-prensa"),

    ("eurostat_methodology", "eurostat",
     "https://ec.europa.eu/eurostat/web/energy/methodology"),
    ("eurostat_methodology", "eurostat",
     "https://ec.europa.eu/eurostat/cache/metadata/en/nrg_bal_esms.htm"),
    ("eurostat_methodology", "eurostat",
     "https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Energy_statistics_-_an_overview"),
]


def _extract_pdf_links_from_html(html: str, base_url: str) -> list[str]:
    from urllib.parse import urljoin
    matches = re.findall(r'href="([^"]+\.pdf[^"]*)"', html, re.IGNORECASE)
    seen: set[str] = set()
    out: list[str] = []
    for href in matches:
        full = urljoin(base_url, href)
        if full not in seen:
            seen.add(full)
            out.append(full)
    return out


def _crawl_existing_landing_pages() -> list[tuple[str, str, str]]:
    extra: list[tuple[str, str, str]] = []
    if not DOCS_ROOT.exists():
        return extra
    for meta_path in DOCS_ROOT.rglob("*.meta.json"):
        try:
            meta = json.loads(meta_path.read_text())
        except Exception:
            continue
        url = meta.get("url", "")
        category = meta.get("category", "")
        source_id = meta.get("source_id", "")
        if not url or "html" not in (meta.get("content_type") or ""):
            continue
        html_name = meta_path.name.replace(".meta.json", "")
        html_path = meta_path.parent / html_name
        if not html_path.exists():
            continue
        try:
            html = html_path.read_text(errors="ignore")
        except Exception:
            continue
        pdf_links = _extract_pdf_links_from_html(html, url)
        for pdf_url in pdf_links[:12]:
            low = pdf_url.lower()
            if any(skip in low for skip in
                   ["/cookies", "/privacy", "/terms", "favicon", "logo",
                    "/style", "/banner", "selection_procedures",
                    "/jobs", "/career", "vacancy", "/press_kit"]):
                continue
            extra.append((source_id, category, pdf_url))
    return extra


def _try_wayback(client: httpx.Client, url: str) -> str | None:
    try:
        api = "https://archive.org/wayback/available"
        r = fetch_with_retry(client, "GET", api, params={"url": url})
        if r.status_code == 200:
            d = r.json()
            snap = d.get("archived_snapshots", {}).get("closest", {})
            if snap.get("available") and snap.get("url"):
                return snap["url"]
    except Exception:
        pass
    return None


def _docs_dir(category: str) -> Path:
    p = DOCS_ROOT / category
    p.mkdir(parents=True, exist_ok=True)
    return p


def _fetch_one(client: httpx.Client, source_id: str, category: str, url: str,
               try_wayback: bool = True) -> bool:
    slice_key = hashlib.sha1(url.encode()).hexdigest()[:12]
    if already_ok(LAYER, source_id, slice_key):
        return False
    try:
        resp = fetch_with_retry(client, "GET", url, headers={
            "User-Agent": "Mozilla/5.0 archive-eu_electricity_market/1.0",
            "Accept": "text/html,application/pdf,*/*",
        })
    except Exception as exc:
        record_slice(LAYER, source_id, slice_key, "fail", url=url, error=str(exc))
        return False
    if resp.status_code != 200:
        record_slice(LAYER, source_id, slice_key, "fail", url=url, http=resp.status_code)
        if try_wayback and resp.status_code in {404, 403}:
            wb = _try_wayback(client, url)
            if wb and wb != url:
                return _fetch_one(client, source_id, f"{category}/wayback", wb, try_wayback=False)
        return False

    ctype = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    ext = ".pdf" if "pdf" in ctype else ".html"
    docs_dir = _docs_dir(category)
    raw_path = docs_dir / f"{slice_key}{ext}"
    write_bytes_atomic(raw_path, resp.content)
    record_slice(LAYER, source_id, slice_key, "ok",
                 url=url, bytes=len(resp.content), sha16=sha16(resp.content),
                 content_type=ctype)
    sidecar = raw_path.with_suffix(raw_path.suffix + ".meta.json")
    sidecar.write_text(json.dumps({
        "source_id": source_id, "category": category, "url": url,
        "content_type": ctype, "bytes": len(resp.content),
        "sha16": sha16(resp.content),
    }, indent=2))
    return True


def main() -> None:
    n_attempted = 0
    n_ok = 0
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        for source_id, category, url in EXTRA_URLS:
            n_attempted += 1
            if _fetch_one(client, source_id, category, url):
                n_ok += 1
        print(f"round 1 (curated): {n_ok}/{n_attempted} ok")

        crawled = _crawl_existing_landing_pages()
        existing_keys = {hashlib.sha1(u.encode()).hexdigest()[:12]
                         for _, _, u in EXTRA_URLS}
        crawled = [t for t in crawled
                   if hashlib.sha1(t[2].encode()).hexdigest()[:12] not in existing_keys]
        round2_ok = 0
        for source_id, category, url in crawled[:80]:
            n_attempted += 1
            if _fetch_one(client, source_id, category, url, try_wayback=False):
                n_ok += 1
                round2_ok += 1
        print(f"round 2 (1-hop crawl): {round2_ok}/{len(crawled[:80])} ok "
              f"(of {len(crawled)} total candidate links)")

    log_bootstrap("documents-expand", "completed", artifacts=n_ok)
    print(f"\nTotal: {n_ok} new artifacts archived ({n_attempted} attempts)")


if __name__ == "__main__":
    main()
