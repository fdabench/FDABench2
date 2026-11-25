from __future__ import annotations

from pathlib import Path
import yaml

SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = SCENARIO_ROOT / "sources.yaml"


NEW_VIROLOGY_SOURCES = [
    {
        "id": "cdc_resp_naat_positivity",
        "name": "CDC Percent Positivity of Respiratory Viruses by NAAT (rgnm-fkqb)",
        "layer": "lab_virology",
        "official_url": "https://data.cdc.gov/d/rgnm-fkqb",
        "description": (
            "Weekly percent test positivity by pathogen "
            "(RSV, SARS-CoV-2, Adenovirus, HMPV, HCOV, PIV, RV/EV) and "
            "subtype across National / Region 1-10 / State-aggregate. "
            "SODA-based replacement for Delphi NREVSS state coverage "
            "(Delphi anonymous rate-limited; see Hook 9)."
        ),
        "acquisition_mode": "structured_download",
        "artifact_format": "json",
        "cadence": "weekly",
        "refresh_strategy": "replace_window",
        "priority": "high",
        "time_scope": {"start": "2023-W01", "end": "2026-W16", "last_extracted": None},
        "entities": ["state", "hhs_region", "mmwr_week", "virus_subtype"],
        "join_keys": ["level", "mmwrweek_end", "pathogen", "subtype"],
        "join_strength": "moderate",
        "supports_tables": ["fact_virology_weekly"],
        "outputs": [
            "output/datasets/lab_virology/raw/cdc_resp_naat_positivity/",
            "output/datasets/lab_virology/tables/cdc_resp_naat_positivity/",
        ],
        "script": "scripts/virology_soda.py",
        "implementation_status": "implemented",
        "notes": [
            "SODA endpoint: https://data.cdc.gov/resource/rgnm-fkqb.json",
            "Influenza is NOT in this dataset — the seuz-s2cv source covers flu.",
            "level='State' returns aggregated whole-state-level rows; encoded as state_code='STATE_AGG'.",
        ],
    },
    {
        "id": "cdc_resp_pathogen_positivity_natl",
        "name": "CDC Percent of Tests Positive for Viral Respiratory Pathogens (seuz-s2cv)",
        "layer": "lab_virology",
        "official_url": "https://data.cdc.gov/d/seuz-s2cv",
        "description": (
            "Weekly national percent test positivity for Influenza, "
            "COVID-19, and RSV. Compact (~558 rows) but covers Flu which "
            "rgnm-fkqb does not."
        ),
        "acquisition_mode": "structured_download",
        "artifact_format": "json",
        "cadence": "weekly",
        "refresh_strategy": "replace_window",
        "priority": "high",
        "time_scope": {"start": "2023-W01", "end": "2026-W16", "last_extracted": None},
        "entities": ["mmwr_week", "pathogen"],
        "join_keys": ["week_end", "pathogen"],
        "join_strength": "moderate",
        "supports_tables": ["fact_virology_weekly"],
        "outputs": [
            "output/datasets/lab_virology/raw/cdc_resp_pathogen_positivity_natl/",
            "output/datasets/lab_virology/tables/cdc_resp_pathogen_positivity_natl/",
        ],
        "script": "scripts/virology_soda.py",
        "implementation_status": "implemented",
        "notes": [
            "SODA endpoint: https://data.cdc.gov/resource/seuz-s2cv.json",
            "National level only; state_code='US' on ingest.",
        ],
    },
]


def main() -> None:
    data = yaml.safe_load(SOURCES_PATH.read_text())

    by_id = {s["id"]: s for s in data["sources"]}

    if "cdc_fluview_ilinet" in by_id:
        s = by_id["cdc_fluview_ilinet"]
        s["implementation_status"] = "partial"
        notes = s.get("notes") or []
        notes.append(
            "PARTIAL: Delphi anonymous rate limit blocked nat/HHS and ~37/51 "
            "states. Cached state-level coverage is AK-IL alphabetically. "
            "See Hook 9 in notes/task_design_hooks.md and run with "
            "DELPHI_API_KEY env var to fill."
        )
        s["notes"] = notes
    if "cdc_fluview_nrevss" in by_id:
        s = by_id["cdc_fluview_nrevss"]
        s["implementation_status"] = "skipped"
        notes = s.get("notes") or []
        notes.append(
            "SKIPPED: Delphi anonymous rate limit. Replaced by two SODA "
            "sources (cdc_resp_naat_positivity + cdc_resp_pathogen_positivity_natl) "
            "which together cover all three pathogens."
        )
        s["notes"] = notes

    for sid in [
        "cdc_resp_net", "cdc_nchs_pi_mortality_state", "cdc_nchs_pi_mortality_natl",
        "cdc_fluvaxview", "cdc_covid_vax_jurisdiction", "census_acs5_state_population",
        "noaa_ghcnd_state_weekly", "cdc_mmwr_pdfs", "cdc_acip_recommendations",
    ]:
        if sid in by_id:
            by_id[sid]["implementation_status"] = "implemented"

    existing_ids = {s["id"] for s in data["sources"]}
    for new_src in NEW_VIROLOGY_SOURCES:
        if new_src["id"] not in existing_ids:
            data["sources"].append(new_src)

    SOURCES_PATH.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    print("sources.yaml updated")


if __name__ == "__main__":
    main()
