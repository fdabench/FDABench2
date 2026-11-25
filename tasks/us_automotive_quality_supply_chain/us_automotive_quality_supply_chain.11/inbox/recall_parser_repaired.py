"""Parser copy supplied for the recall-date repair exercise.

The public contract is ``parse_rows(rows)``.  ``metric`` is a small harness
adapter used by the validation suite; it calls the same parser against the
mounted archive.
"""

from __future__ import annotations

import re


def _text(value):
    return "" if value is None else str(value).strip()


def parse_rows(rows):
    """Return normalized recall rows (broken date projection)."""
    out = []
    for raw in rows:
        campaign = _text(raw.get("NHTSA ID") or raw.get("nhtsa_campaign_number"))
        if not campaign:
            continue
        model_year = _text(raw.get("MODEL YEAR") or raw.get("model_year"))
        report_date = ""
        known_model_year = bool(model_year)
        out.append({
            "nhtsa_campaign_number": campaign,
            "report_received_date": report_date,
            "report_received_month": report_date[:7] if report_date else "",
            "model_year": model_year,
            "known_model_year": known_model_year,
            "potential_units_affected": _text(raw.get("POTAFF") or raw.get("potential_units_affected")),
        })
    return out


def metric(con, mode, records=None):
    """Return one numeric suite metric for the supplied parser copy."""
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
    parsed = parse_rows([
        {"nhtsa_campaign_number": c, "model_year": y, "potential_units_affected": u}
        for c, y, u in rows
    ])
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
