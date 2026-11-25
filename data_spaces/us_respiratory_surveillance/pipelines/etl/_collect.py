from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

import httpx

SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SCENARIO_ID = "us_respiratory_surveillance"

WINDOW_START = (2023, 1)
WINDOW_END = (2026, 16)


def manifest_path(layer: str) -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def doc_manifest_path(layer: str, source_id: str) -> Path:
    p = SCENARIO_ROOT / "output" / "documents" / layer / source_id / "_manifest.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def decisions_path() -> Path:
    p = SCENARIO_ROOT / "output" / "summary" / "decisions.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open("a") as fh:
        fh.write(json.dumps(row, default=str) + "\n")


def already_ok(manifest: Path, source_id: str, slice_key: str) -> bool:
    if not manifest.exists():
        return False
    for line in manifest.read_text().splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("source_id") == source_id and r.get("slice_key") == slice_key and r.get("status") == "ok":
            return True
    return False


def record_dataset_slice(layer: str, source_id: str, slice_key: str, status: str, **extra: Any) -> None:
    append_jsonl(manifest_path(layer), {
        "source_id": source_id,
        "slice_key": slice_key,
        "status": status,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    })


def record_doc_slice(layer: str, source_id: str, slice_key: str, status: str, **extra: Any) -> None:
    append_jsonl(doc_manifest_path(layer, source_id), {
        "source_id": source_id,
        "slice_key": slice_key,
        "status": status,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    })


def log_decision(phase: str, source_id: str | None, decision: str, reason: str) -> None:
    append_jsonl(decisions_path(), {
        "ts": datetime.now(timezone.utc).isoformat(),
        "phase": phase,
        "source_id": source_id,
        "decision": decision,
        "reason": reason,
    })


def fetch_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    timeout: float = 60.0,
    max_attempts: int = 5,
    **kw: Any,
) -> httpx.Response:
    last_exc: Exception | None = None
    resp: httpx.Response | None = None
    for attempt in range(max_attempts):
        try:
            resp = client.request(method, url, timeout=timeout, **kw)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt >= 2:
                break
            time.sleep(min(2 ** attempt, 30))
            continue
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            time.sleep(min(2 ** attempt + random.random(), 120))
            continue
        if 400 <= resp.status_code < 500 and attempt == 0 and resp.status_code != 404:
            time.sleep(1)
            continue
        return resp
    if resp is not None:
        return resp
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"fetch_with_retry exhausted with no response: {url}")


_BUFFER_BOUNDARIES = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024, 4 * 1024 * 1024, 8 * 1024 * 1024]


def integrity_pdf(content: bytes) -> tuple[bool, str]:
    if len(content) < 1024:
        return False, "pdf_too_small"
    tail = content[-1024:]
    if b"%%EOF" not in tail:
        return False, "pdf_missing_eof"
    for b in _BUFFER_BOUNDARIES:
        if abs(len(content) - b) <= 256:
            return False, f"pdf_buffer_boundary_{b}"
    return True, ""


def integrity_html(content: bytes) -> tuple[bool, str]:
    text = content.decode("utf-8", errors="ignore")
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    visible = re.sub(r"\s+", " ", text).strip()
    if len(visible.encode("utf-8")) < 4096:
        return False, f"html_visible_too_small_{len(visible)}"
    for b in _BUFFER_BOUNDARIES:
        if abs(len(content) - b) <= 256:
            return False, f"html_buffer_boundary_{b}"
    return True, ""


def integrity_json(content: bytes) -> tuple[bool, str]:
    try:
        json.loads(content)
    except Exception as exc:
        return False, f"json_parse_fail:{exc.__class__.__name__}"
    for b in _BUFFER_BOUNDARIES:
        if abs(len(content) - b) <= 256:
            return False, f"json_buffer_boundary_{b}"
    return True, ""


def sha16(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()[:16]


def _saturday_of_week_containing(d: date) -> date:
    days_until_sat = (5 - d.weekday()) % 7
    return d + timedelta(days=days_until_sat)


def _mmwr_year_week(d: date) -> tuple[int, int]:
    sat = _saturday_of_week_containing(d)
    year = sat.year
    jan4 = date(year, 1, 4)
    week1_sat = _saturday_of_week_containing(jan4)
    if sat < week1_sat:
        year -= 1
        jan4 = date(year, 1, 4)
        week1_sat = _saturday_of_week_containing(jan4)
    week = ((sat - week1_sat).days // 7) + 1
    return year, week


def mmwr_week_start_end(year: int, week: int) -> tuple[date, date]:
    jan4 = date(year, 1, 4)
    week1_sat = _saturday_of_week_containing(jan4)
    sat = week1_sat + timedelta(weeks=week - 1)
    sun = sat - timedelta(days=6)
    return sun, sat


def iter_mmwr_weeks(start: tuple[int, int], end: tuple[int, int]) -> Iterator[tuple[int, int]]:
    cur_year, cur_week = start
    end_year, end_week = end
    while True:
        yield cur_year, cur_week
        if (cur_year, cur_week) == (end_year, end_week):
            return
        next_sat = mmwr_week_start_end(cur_year, cur_week)[1] + timedelta(weeks=1)
        cur_year, cur_week = _mmwr_year_week(next_sat)


def epiweek_int(year: int, week: int) -> int:
    return year * 100 + week


def all_weeks() -> list[tuple[int, int]]:
    return list(iter_mmwr_weeks(WINDOW_START, WINDOW_END))


US_STATES: list[tuple[str, str, str, str, str]] = [
    ("AL", "01", "Alabama",        "HHS4",  "East South Central"),
    ("AK", "02", "Alaska",         "HHS10", "Pacific"),
    ("AZ", "04", "Arizona",        "HHS9",  "Mountain"),
    ("AR", "05", "Arkansas",       "HHS6",  "West South Central"),
    ("CA", "06", "California",     "HHS9",  "Pacific"),
    ("CO", "08", "Colorado",       "HHS8",  "Mountain"),
    ("CT", "09", "Connecticut",    "HHS1",  "New England"),
    ("DE", "10", "Delaware",       "HHS3",  "South Atlantic"),
    ("DC", "11", "District of Columbia","HHS3","South Atlantic"),
    ("FL", "12", "Florida",        "HHS4",  "South Atlantic"),
    ("GA", "13", "Georgia",        "HHS4",  "South Atlantic"),
    ("HI", "15", "Hawaii",         "HHS9",  "Pacific"),
    ("ID", "16", "Idaho",          "HHS10", "Mountain"),
    ("IL", "17", "Illinois",       "HHS5",  "East North Central"),
    ("IN", "18", "Indiana",        "HHS5",  "East North Central"),
    ("IA", "19", "Iowa",           "HHS7",  "West North Central"),
    ("KS", "20", "Kansas",         "HHS7",  "West North Central"),
    ("KY", "21", "Kentucky",       "HHS4",  "East South Central"),
    ("LA", "22", "Louisiana",      "HHS6",  "West South Central"),
    ("ME", "23", "Maine",          "HHS1",  "New England"),
    ("MD", "24", "Maryland",       "HHS3",  "South Atlantic"),
    ("MA", "25", "Massachusetts",  "HHS1",  "New England"),
    ("MI", "26", "Michigan",       "HHS5",  "East North Central"),
    ("MN", "27", "Minnesota",      "HHS5",  "West North Central"),
    ("MS", "28", "Mississippi",    "HHS4",  "East South Central"),
    ("MO", "29", "Missouri",       "HHS7",  "West North Central"),
    ("MT", "30", "Montana",        "HHS8",  "Mountain"),
    ("NE", "31", "Nebraska",       "HHS7",  "West North Central"),
    ("NV", "32", "Nevada",         "HHS9",  "Mountain"),
    ("NH", "33", "New Hampshire",  "HHS1",  "New England"),
    ("NJ", "34", "New Jersey",     "HHS2",  "Middle Atlantic"),
    ("NM", "35", "New Mexico",     "HHS6",  "Mountain"),
    ("NY", "36", "New York",       "HHS2",  "Middle Atlantic"),
    ("NC", "37", "North Carolina", "HHS4",  "South Atlantic"),
    ("ND", "38", "North Dakota",   "HHS8",  "West North Central"),
    ("OH", "39", "Ohio",           "HHS5",  "East North Central"),
    ("OK", "40", "Oklahoma",       "HHS6",  "West South Central"),
    ("OR", "41", "Oregon",         "HHS10", "Pacific"),
    ("PA", "42", "Pennsylvania",   "HHS3",  "Middle Atlantic"),
    ("RI", "44", "Rhode Island",   "HHS1",  "New England"),
    ("SC", "45", "South Carolina", "HHS4",  "South Atlantic"),
    ("SD", "46", "South Dakota",   "HHS8",  "West North Central"),
    ("TN", "47", "Tennessee",      "HHS4",  "East South Central"),
    ("TX", "48", "Texas",          "HHS6",  "West South Central"),
    ("UT", "49", "Utah",           "HHS8",  "Mountain"),
    ("VT", "50", "Vermont",        "HHS1",  "New England"),
    ("VA", "51", "Virginia",       "HHS3",  "South Atlantic"),
    ("WA", "53", "Washington",     "HHS10", "Pacific"),
    ("WV", "54", "West Virginia",  "HHS3",  "South Atlantic"),
    ("WI", "55", "Wisconsin",      "HHS5",  "East North Central"),
    ("WY", "56", "Wyoming",        "HHS8",  "Mountain"),
]

FLUSURV_NET_STATES = {"CA", "CO", "CT", "GA", "MD", "MI", "MN", "NM", "NY", "OR", "TN", "UT"}
RSV_NET_STATES = {"CA", "CO", "CT", "GA", "MD", "MI", "MN", "NM", "NY", "OR", "TN", "UT"}
COVID_NET_STATES = {"CA", "CO", "CT", "GA", "MD", "MI", "MN", "NM", "NY", "OR", "TN", "UT"}

ILINET_EXCLUDED: set[str] = set()


def emit_dim_state() -> Path:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for postal, fips, name, hhs, division in US_STATES:
        rows.append({
            "state_code": fips,
            "state_name": name,
            "state_postal": postal,
            "hhs_region": hhs,
            "census_division": division,
            "in_flusurv_net": int(postal in FLUSURV_NET_STATES),
            "in_rsv_net": int(postal in RSV_NET_STATES),
            "in_covid_net": int(postal in COVID_NET_STATES),
            "in_ilinet": int(postal not in ILINET_EXCLUDED),
        })
    rows.append({
        "state_code": "US", "state_name": "United States", "state_postal": None,
        "hhs_region": None, "census_division": None,
        "in_flusurv_net": 1, "in_rsv_net": 1, "in_covid_net": 1, "in_ilinet": 1,
    })
    for n in range(1, 11):
        rows.append({
            "state_code": f"HHS{n}", "state_name": f"HHS Region {n}", "state_postal": None,
            "hhs_region": f"HHS{n}", "census_division": None,
            "in_flusurv_net": 1, "in_rsv_net": 1, "in_covid_net": 1, "in_ilinet": 1,
        })
    rows.append({
        "state_code": "STATE_AGG", "state_name": "State-level aggregate (multi-state composite)",
        "state_postal": None, "hhs_region": None, "census_division": None,
        "in_flusurv_net": 0, "in_rsv_net": 0, "in_covid_net": 0, "in_ilinet": 0,
    })
    out_path = out_dir / "dim_state.csv"
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return out_path


def emit_dim_mmwr_week() -> Path:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for y, w in iter_mmwr_weeks(WINDOW_START, WINDOW_END):
        sun, sat = mmwr_week_start_end(y, w)
        if sun.month >= 8:
            season = f"{sun.year}-{str(sun.year + 1)[-2:]}"
        else:
            season = f"{sun.year - 1}-{str(sun.year)[-2:]}"
        rows.append({
            "mmwr_year": y, "mmwr_week": w,
            "epiweek": epiweek_int(y, w),
            "week_start": sun.isoformat(),
            "week_end": sat.isoformat(),
            "season_label": season,
        })
    out_path = out_dir / "dim_mmwr_week.csv"
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return out_path


def emit_dim_pathogen() -> Path:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        {"pathogen_code": "FLU",   "pathogen_label": "Influenza"},
        {"pathogen_code": "COVID", "pathogen_label": "COVID-19 (SARS-CoV-2)"},
        {"pathogen_code": "RSV",   "pathogen_label": "Respiratory Syncytial Virus"},
    ]
    out_path = out_dir / "dim_pathogen.csv"
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return out_path


def emit_dim_virus_subtype() -> Path:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        {"subtype_code": "A_H1N1",       "parent_pathogen": "FLU", "subtype_label": "Influenza A (H1N1)pdm09"},
        {"subtype_code": "A_H3N2",       "parent_pathogen": "FLU", "subtype_label": "Influenza A (H3N2)"},
        {"subtype_code": "A_UNSUBTYPED", "parent_pathogen": "FLU", "subtype_label": "Influenza A (subtype not determined)"},
        {"subtype_code": "B_VICTORIA",   "parent_pathogen": "FLU", "subtype_label": "Influenza B (Victoria lineage)"},
        {"subtype_code": "B_YAMAGATA",   "parent_pathogen": "FLU", "subtype_label": "Influenza B (Yamagata lineage)"},
        {"subtype_code": "B_LINEAGE_NA", "parent_pathogen": "FLU", "subtype_label": "Influenza B (lineage not determined)"},
    ]
    out_path = out_dir / "dim_virus_subtype.csv"
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return out_path


def emit_dim_age_group() -> Path:
    out_dir = SCENARIO_ROOT / "output" / "datasets" / "_dimensions" / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for code, label, lo, hi in [
        ("0-4", "0-4 years", 0, 4),
        ("5-24", "5-24 years", 5, 24),
        ("25-49", "25-49 years", 25, 49),
        ("50-64", "50-64 years", 50, 64),
        ("65+", "65 years and older", 65, None),
        ("total", "All ages", 0, None),
    ]:
        rows.append({"source_id": "cdc_fluview_ilinet", "age_group_code": code,
                     "age_group_label": label, "age_min": lo, "age_max": hi})
    for code, label, lo, hi in [
        ("0-17", "0-17 years", 0, 17),
        ("18-49", "18-49 years", 18, 49),
        ("50-64", "50-64 years", 50, 64),
        ("65+", "65 years and older", 65, None),
        ("all", "All ages", 0, None),
    ]:
        rows.append({"source_id": "cdc_resp_net_covid", "age_group_code": code,
                     "age_group_label": label, "age_min": lo, "age_max": hi})
    for code, label, lo, hi in [
        ("0-4", "0-4 years", 0, 4),
        ("5-17", "5-17 years", 5, 17),
        ("18-49", "18-49 years", 18, 49),
        ("50-64", "50-64 years", 50, 64),
        ("65+", "65 years and older", 65, None),
        ("all", "All ages", 0, None),
    ]:
        rows.append({"source_id": "cdc_resp_net_flu", "age_group_code": code,
                     "age_group_label": label, "age_min": lo, "age_max": hi})
    for code, label, lo, hi in [
        ("<6mo", "Under 6 months", 0, 0),
        ("6-12mo", "6-11 months", 0, 0),
        ("1-4", "1-4 years", 1, 4),
        ("5-17", "5-17 years", 5, 17),
        ("18-49", "18-49 years", 18, 49),
        ("50-64", "50-64 years", 50, 64),
        ("65+", "65 years and older", 65, None),
        ("all", "All ages", 0, None),
    ]:
        rows.append({"source_id": "cdc_resp_net_rsv", "age_group_code": code,
                     "age_group_label": label, "age_min": lo, "age_max": hi})
    for code, label, lo, hi in [
        ("6mo-17", "6 months-17 years", 0, 17),
        ("18-49", "18-49 years", 18, 49),
        ("50-64", "50-64 years", 50, 64),
        ("65+", "65 years and older", 65, None),
        ("6mo+", "6 months and older", 0, None),
    ]:
        rows.append({"source_id": "cdc_fluvaxview", "age_group_code": code,
                     "age_group_label": label, "age_min": lo, "age_max": hi})
    rows.append({"source_id": "cdc_covid_vax_jurisdiction", "age_group_code": "all",
                 "age_group_label": "Total population", "age_min": 0, "age_max": None})

    out_path = out_dir / "dim_age_group.csv"
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["source_id", "age_group_code", "age_group_label", "age_min", "age_max"])
        w.writeheader()
        w.writerows(rows)
    return out_path


def write_last_extracted(source_id: str) -> None:
    p = SCENARIO_ROOT / "output" / "summary" / "_source_last_extracted.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    append_jsonl(p, {"source_id": source_id, "last_extracted": datetime.now(timezone.utc).isoformat()})
