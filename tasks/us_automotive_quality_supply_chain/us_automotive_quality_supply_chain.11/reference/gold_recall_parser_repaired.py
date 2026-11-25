"""Reference implementation for the recall parser repair suite."""

from __future__ import annotations

import re


def _text(value):
    return "" if value is None else str(value).strip()


def _date(raw, campaign):
    value = _text(raw.get("RCDATE") or raw.get("Report Received Date") or raw.get("report_received_date"))
    if value:
        if re.fullmatch(r"\d{8}", value):
            return f"{value[:4]}-{value[4:6]}-{value[6:8]}"
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return value
    m = re.match(r"^(\d{2})", campaign)
    return f"20{m.group(1)}-01-01" if m else ""


def parse_rows(rows):
    out = []
    for raw in rows:
        campaign = _text(raw.get("NHTSA ID") or raw.get("nhtsa_campaign_number"))
        if not campaign:
            continue
        model_year = _text(raw.get("MODEL YEAR") or raw.get("model_year"))
        out.append({
            "nhtsa_campaign_number": campaign,
            "report_received_date": _date(raw, campaign),
            "report_received_month": _date(raw, campaign)[:7] if _date(raw, campaign) else "",
            "model_year": model_year,
            "known_model_year": bool(model_year and model_year != "9999"),
            "potential_units_affected": _text(raw.get("POTAFF") or raw.get("potential_units_affected")),
        })
    return out


def metric(con, mode, records=None):
    if records is not None:
        parsed = parse_rows(records)
        if mode == "explicit_date_normalization":
            return int(bool(parsed) and parsed[0]["report_received_date"] == "2024-03-15")
        if mode == "unknown_sentinel_preserved":
            return int(bool(parsed) and parsed[0]["model_year"] == "9999" and not parsed[0]["known_model_year"])
        return len(parsed)
    rows = con.execute(
        "SELECT nhtsa_campaign_number, model_year, potential_units_affected FROM fact_recall_campaign"
    ).fetchall()
    parsed = parse_rows([{"nhtsa_campaign_number": c, "model_year": y, "potential_units_affected": u} for c, y, u in rows])
    if mode == "build_all_rows":
        return len(parsed)
    if mode == "dated_rows":
        return sum(bool(r["report_received_date"]) for r in parsed)
    if mode == "known_year_rows":
        return sum(r["known_model_year"] for r in parsed)
    if mode == "unknown_year_rows":
        return sum(r["model_year"] == "9999" for r in parsed)
    if mode == "campaign_count":
        return len({r["nhtsa_campaign_number"] for r in parsed})
    if mode == "dedup_units":
        by_campaign = {}
        for r in parsed:
            try:
                units = int(r["potential_units_affected"])
            except (TypeError, ValueError):
                continue
            by_campaign[r["nhtsa_campaign_number"]] = max(by_campaign.get(r["nhtsa_campaign_number"], 0), units)
        return sum(by_campaign.values())
    if mode.startswith("campaign_year_"):
        yy = mode.rsplit("_", 1)[-1]
        return sum(r["nhtsa_campaign_number"].startswith(yy) for r in parsed)
    raise ValueError(f"unknown mode: {mode}")

