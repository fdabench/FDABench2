"""Source-specific computations for the STM-REV-01 revision tasks."""
import html
import json
import re
from pathlib import Path

import duckdb

from sources import src


def stm_rev_01_document(relative_path):
    text = Path(src(relative_path, "steam_public_user_behavior_foundation")).read_text()
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def stm_rev_01_counts(con, table, date_column, first_month, last_month,
                      signal, positive, negative):
    columns = {row[0] for row in con.execute(f"DESCRIBE {table}").fetchall()}
    expression = signal if signal in columns else "CAST(NULL AS VARCHAR)"
    total, pos, neg = con.execute(f"""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE LOWER(TRIM({expression})) = ?),
               COUNT(*) FILTER (WHERE LOWER(TRIM({expression})) = ?)
        FROM {table}
        WHERE SUBSTR({date_column}, 1, 7) BETWEEN ? AND ?
    """, [positive.lower(), negative.lower(), first_month, last_month]).fetchone()
    return {
        "review_count": total,
        "positive_reviews": pos,
        "negative_reviews": neg,
        "unclassified_reviews": total - pos - neg,
        "positive_share_pct": round(100 * pos / total, 2),
    }


def stm_rev_01(role):
    scenario = "steam_public_user_behavior_foundation"
    evidence = {}
    with duckdb.connect(src(f"duckdb/{scenario}.duckdb", scenario), read_only=True) as con:
        if role == "C":
            api_path = "documents/reference_docs/reviews_api_doc.html"
            store_path = "documents/reference_docs/steam_reviews_store.html"
            api = stm_rev_01_document(api_path)
            definition = re.search(
                r"(\w+)\s*-\s*(true|false) means it was a positive recommendation", api
            )
            if definition is None:
                raise ValueError("The API documentation does not identify its positive sentiment signal")
            signal, positive = definition.groups()
            negative = {"true": "false", "false": "true"}[positive]
            store = stm_rev_01_document(store_path)
            migration = re.search(
                r"Any Steam Recommendations[^.]*automatically converted to Steam Reviews\.", store
            )
            historical = dict(con.execute("""
                SELECT recommendation, COUNT(*)
                FROM fact_zenodo_historical_steam_review
                WHERE SUBSTR(date_posted, 1, 7) BETWEEN '2010-12' AND '2019-02'
                GROUP BY recommendation ORDER BY recommendation
            """).fetchall())
            historical_positive = next(v for v in historical if v.lower() == "recommended")
            historical_negative = next(v for v in historical if v.lower() == "not recommended")
            scope = (con, "fact_steam_review", "review_created_month", "2026-04", "2026-05")
            answer = stm_rev_01_counts(*scope, signal, positive, negative)
            naive = stm_rev_01_counts(*scope, "recommendation", historical_positive, historical_negative)
            answer["recommendation_continuity"] = (
                "Preserved in the review product" if migration
                else "Not established by the documentation"
            )
            evidence = {
                api_path: definition.group(0),
                store_path: migration.group(0) if migration else None,
                "historical_sentiment_counts": historical,
            }
            context = (
                "Apply the historical recommendation text predicate to the current capture. "
                "An absent field is projected as NULL, so it yields no classified matches; "
                "a direct SQL reference to that absent field would fail to bind."
            )
        elif role == "K":
            scope = (con, "fact_zenodo_historical_steam_review", "date_posted", "2010-12", "2019-02")
            answer = stm_rev_01_counts(*scope, "recommendation", "Recommended", "Not Recommended")
            naive = stm_rev_01_counts(*scope, "voted_up", "true", "false")
            context = (
                "Apply the current API boolean sentiment predicate to the historical corpus. "
                "An absent field is projected as NULL, so it yields no classified matches; "
                "a direct SQL reference to that absent field would fail to bind."
            )
        else:
            raise ValueError(f"Unsupported STM-REV-01 role: {role}")
    fingerprints = {
        field: {"correct": answer[field], "naive": value,
                "tol": 0.01 if field == "positive_share_pct" else 0, "context": context}
        for field, value in naive.items() if value != answer[field]
    }
    return {
        "task_id": f"{scenario}.g11v_stm_rev_01_{role.lower()}",
        "answer": answer,
        "fingerprints": fingerprints,
        "evidence": evidence,
    }


def stm_rev_01_pilot2_data():
    from bs4 import BeautifulSoup
    from datetime import datetime, timezone

    scenario = "steam_public_user_behavior_foundation"
    path = "documents/steam_store_html/store_app_105600.html"
    soup = BeautifulSoup(Path(src(path, scenario)).read_text(), "html.parser")
    scripts = [node.get_text() for node in soup.find_all("script")
               if "var StoreDefaults =" in node.get_text()]
    payload = json.JSONDecoder().raw_decode(scripts[0].split("var StoreDefaults =", 1)[1].lstrip())[0]
    announcements = [event for event in payload["PartnerEventStore"]
                     if "we have added support for the following languages:" in event["announcement_body"]["body"]]
    if len(announcements) != 1:
        raise ValueError("Expected one localization expansion announcement")
    announcement = announcements[0]
    body = announcement["announcement_body"]["body"]
    expansion = re.search(r"With the launch of [^\n]+we have added support for the following languages:\s*(.*?)\n\s*In addition", body, re.S)
    if expansion is None:
        raise ValueError("The release does not identify its added languages")
    additions = {line.strip() for line in expansion.group(1).splitlines() if line.strip()}
    with duckdb.connect(src(f"duckdb/{scenario}.duckdb", scenario), read_only=True) as con:
        (catalog_languages,) = con.execute(
            "SELECT supported_languages FROM dim_game WHERE steam_appid = ?", ["105600"]
        ).fetchone()
    old = {language.strip() for language in catalog_languages.split(",")}
    counts = {}
    for label in soup.select("label[for^=review_language_]"):
        token = label["for"].removeprefix("review_language_")
        if token in {"all", "mine"}:
            continue
        name = label.contents[0].strip()
        counts[name] = int(re.sub(r"[^0-9]", "", label.select_one(".user_reviews_count").get_text()))
    overall = sum(counts.values())
    if not old <= counts.keys() or not additions <= counts.keys() or old & additions:
        raise ValueError("Language membership does not reconcile with the captured breakdown")
    evidence = {
        "path": path,
        "announcement_title": announcement["event_name"],
        "announcement_date": datetime.fromtimestamp(announcement["announcement_body"]["posttime"], timezone.utc).date().isoformat(),
        "quote": expansion.group(0).rsplit("In addition", 1)[0].strip(),
        "old_languages": sorted(old),
        "added_languages": sorted(additions),
    }
    return old, old | additions, counts, overall, evidence


def stm_rev_01_pilot2_summary(role, languages, counts, overall):
    covered = sum(counts[name] for name in languages)
    if role in {"C", "K"}:
        return {"supported_languages": len(languages), "covered_reviews": covered,
                "coverage_pct": round(100 * covered / overall, 2),
                "uncovered_languages": len(counts.keys() - languages)}
    if role == "N1":
        outside = counts.keys() - languages
        reviews = sum(counts[name] for name in outside)
        return {"uncovered_languages": len(outside), "uncovered_reviews": reviews,
                "uncovered_share_pct": round(100 * reviews / overall, 2),
                "largest_uncovered_language": min(outside, key=lambda name: (-counts[name], name))}
    if role == "N2":
        smaller = {name for name in languages if counts[name] < 20000}
        reviews = sum(counts[name] for name in smaller)
        return {"supported_languages": len(smaller), "covered_reviews": reviews,
                "share_of_supported_pct": round(100 * reviews / covered, 2),
                "share_of_all_pct": round(100 * reviews / overall, 2)}
    raise ValueError(f"Unsupported pilot2 role: {role}")


def stm_rev_01_pilot2(role):
    old_languages, new_languages, counts, overall, evidence = stm_rev_01_pilot2_data()
    old = stm_rev_01_pilot2_summary(role, old_languages, counts, overall)
    new = stm_rev_01_pilot2_summary(role, new_languages, counts, overall)
    answer, other = (old, new) if role == "K" else (new, old)
    context = ("Applies the expanded support list to the archived localization baseline."
               if role == "K" else "Carries the catalog support list forward despite the release announcement.")
    fingerprints = {field: {"correct": answer[field], "naive": value,
                            "tol": (0.01 if field.endswith("_pct") else 0.1) if isinstance(value, (int, float)) else 0,
                            "context": context}
                    for field, value in other.items() if value != answer[field]}
    return {"task_id": f"steam_public_user_behavior_foundation.g11s_stm_rev_01_{role.lower()}",
            "answer": answer, "fingerprints": fingerprints,
            "old_rule_answer": old, "new_rule_answer": new, "evidence": evidence}


def stm_rev_01_old_period(role):
    """Compute an old-period P request and its counterfactual from the captured catalog."""
    old_languages, new_languages, counts, overall, evidence = stm_rev_01_pilot2_data()
    old = stm_rev_01_pilot2_summary(role, old_languages, counts, overall)
    new = stm_rev_01_pilot2_summary(role, new_languages, counts, overall)
    fingerprints = {
        field: {
            "correct": old[field],
            "naive": value,
            "tol": (0.01 if field.endswith("_pct") else 0.1)
            if isinstance(value, (int, float)) else 0,
            "context": "Uses the post-announcement language additions for a request dated before the expansion.",
        }
        for field, value in new.items() if value != old[field]
    }
    task_suffix = "p1" if role == "C" else "p2"
    return {
        "task_id": f"steam_public_user_behavior_foundation.g11u_stm_rev_01_{task_suffix}",
        "answer": old,
        "fingerprints": fingerprints,
        "old_rule_answer": old,
        "new_rule_answer": new,
        "evidence": evidence,
    }
