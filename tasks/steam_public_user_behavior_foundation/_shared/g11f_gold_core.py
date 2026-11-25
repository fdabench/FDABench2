"""Data-derived references for the Steam R2 supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import os
from decimal import Decimal
from pathlib import Path

import duckdb
from bs4 import BeautifulSoup


def r2s_root():
    return Path(os.environ.get(
        "STEAM_DATA_ROOT",
        f"{_DATA_ROOT}/steam_public_user_behavior_foundation",
    ))


def r2s_connection():
    return duckdb.connect(str(r2s_root() / "output/duckdb/steam_public_user_behavior_foundation.duckdb"), read_only=True)


def r2s_percent(text):
    return Decimal(text.strip().removesuffix("%"))


def r2s_round(value):
    return float(round(value, 4))


def r2s_reviews(appid, metric):
    records = []
    paths = sorted((r2s_root() / "output/datasets/steam_reviews_api/raw").glob(f"reviews_{appid}_page_*.json"))
    assert paths
    for path in paths:
        records.extend(json.loads(path.read_text())["reviews"])
    assert len({r["recommendationid"] for r in records}) == len(records)
    with r2s_connection() as con:
        assert metric in {"playtime_forever", "playtime_at_review"}
        stored = dict(con.execute(
            f"SELECT author_steamid, {metric} FROM dim_review_author_public"
        ).fetchall())
    return records, stored


def r2s_author(p):
    records, stored = r2s_reviews(p["appid"], "playtime_forever")
    with r2s_connection() as con:
        first = con.execute(
            "SELECT author_steamid, source_appid_first_seen, first_seen_recommendationid, playtime_forever "
            "FROM dim_review_author_public WHERE author_steamid IN (SELECT unnest(?))",
            [[r["author"]["steamid"] for r in records]]
        ).fetchall()
    first_payloads = {}
    for appid in sorted({r[1] for r in first}):
        for path in sorted((r2s_root() / "output/datasets/steam_reviews_api/raw").glob(f"reviews_{appid}_page_*.json")):
            for review in json.loads(path.read_text())["reviews"]:
                first_payloads[review["recommendationid"]] = review
    assert all(int(minutes) == first_payloads[rid]["author"]["playtime_forever"] for _, _, rid, minutes in first)
    differences = [r["author"]["playtime_forever"] - int(stored[r["author"]["steamid"]]) for r in records]

    def summarize(deltas):
        return {"mismatched_reviewers": sum(d != 0 for d in deltas),
                "net_minutes_difference": sum(deltas),
                "largest_absolute_difference": max(abs(d) for d in deltas),
                "matching_reviewers": sum(d == 0 for d in deltas)}
    correct = summarize(differences)
    naive = summarize([0 for _ in records])
    return correct, naive, "Joining a review to the author dimension by author alone substitutes the first captured app's playtime."


def r2s_survey():
    path = r2s_root() / "output/documents/reference_docs/steam_hardware_survey.html"
    return BeautifulSoup(path.read_text(), "html.parser")


def r2s_vr(p):
    with r2s_connection() as con:
        rows = dict(con.execute("SELECT item_name, percentage FROM fact_hardware_survey_item WHERE survey_category = ?", ["VR Headsets"]).fetchall())
    adoption_label = "Steam users with VR Headsets"
    adoption = r2s_percent(rows[adoption_label]) / 100
    conditional = sum(r2s_percent(rows[name]) for name in p["headsets"]) / 100
    detail = r2s_survey().select_one("#cat10_details")
    labels = [x.get_text(" ", strip=True) for x in detail.select(".stats_col_mid.data_row")]
    percentages = [r2s_percent(x.get_text(" ", strip=True)) for x in detail.select(".stats_col_right.data_row")]
    raw = dict(zip(labels, percentages))
    assert raw[adoption_label] / 100 == adoption
    assert all(raw[name] == r2s_percent(value) for name, value in rows.items())
    assert abs(sum(v for k, v in raw.items() if k != adoption_label) - 100) <= Decimal("0.1")
    assert detail.select_one(".stats_col_mid.total_row").get_text(" ", strip=True) == adoption_label

    def summarize(reach):
        return {"all_user_reach_pct": r2s_round(reach * 100),
                "other_user_share_pct": r2s_round((1 - reach) * 100),
                "other_users_per_owner": r2s_round((1 - reach) / reach),
                "reach_decision": "Above target" if reach * 100 > Decimal(str(p["target_pct"])) else "At or below target"}
    return summarize(conditional * adoption), summarize(conditional), "Headset model percentages describe VR users; applying them directly to all Steam users overstates reach."


def r2s_source(task_path, computation, parameters):
    task = json.loads(Path(task_path).read_text())
    correct, naive, context = computation(parameters)
    fields = task["deliverable"]["answer_spec"]["fields"]
    fingerprints = {field: {"correct": value, "naive": naive[field],
                    "tol": fields[field].get("tolerance", 0), "context": context}
                    for field, value in correct.items() if naive[field] != value}
    assert fingerprints
    for fp in fingerprints.values():
        if isinstance(fp["correct"], (int, float)):
            assert abs(fp["correct"] - fp["naive"]) >= 3 * fp["tol"]
    return {"task_id": task["task_id"], "answer": correct, "fingerprints": fingerprints}
