
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

from _common import SCENARIO_DIR, DB_PATH, tables_dir

csv.field_size_limit(sys.maxsize)


def _short_hash(s: str, n: int = 12) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


def _iter_csv(path: Path):
    with open(path, "r", encoding="utf-8", newline="") as fh:
        r = csv.DictReader(fh)
        for row in r:
            yield row


def _exec_many(conn: sqlite3.Connection, sql: str, rows, batch: int = 5000) -> int:
    cur = conn.cursor()
    total = 0
    buf = []
    for r in rows:
        buf.append(r)
        if len(buf) >= batch:
            cur.executemany(sql, buf)
            total += len(buf)
            buf.clear()
    if buf:
        cur.executemany(sql, buf)
        total += len(buf)
    conn.commit()
    return total


def load_dim_date(conn: sqlite3.Connection) -> int:
    conn.execute("DELETE FROM dim_date")
    start = dt.date(1995, 1, 1)
    end = dt.date(2026, 12, 31)
    sql = (
        "INSERT OR IGNORE INTO dim_date "
        "(date_iso, year, quarter, month, month_name, week_iso, day_of_month, "
        " day_of_week, day_of_week_name, day_of_year, is_weekend, "
        " is_month_start, is_month_end, is_quarter_end, is_year_end, season) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    def gen():
        d = start
        while d <= end:
            iso_year, iso_week, _ = d.isocalendar()
            month_to_quarter = (d.month - 1) // 3 + 1
            month_to_season = {12: "winter", 1: "winter", 2: "winter",
                               3: "spring", 4: "spring", 5: "spring",
                               6: "summer", 7: "summer", 8: "summer",
                               9: "fall", 10: "fall", 11: "fall"}[d.month]
            yield (
                d.isoformat(), str(d.year), str(month_to_quarter), str(d.month),
                d.strftime("%B"), f"{iso_year}-W{iso_week:02d}",
                str(d.day), str(d.weekday()), d.strftime("%A"),
                str(d.timetuple().tm_yday),
                "1" if d.weekday() >= 5 else "0",
                "1" if d.day == 1 else "0",
                "1" if (d + dt.timedelta(days=1)).day == 1 else "0",
                "1" if d.month in (3, 6, 9, 12) and (d + dt.timedelta(days=1)).day == 1 else "0",
                "1" if d.month == 12 and d.day == 31 else "0",
                month_to_season,
            )
            d += dt.timedelta(days=1)
    return _exec_many(conn, sql, gen())


def _epoch_ms_to_date(s: str) -> str:
    try:
        return dt.datetime.utcfromtimestamp(int(s) / 1000).date().isoformat()
    except Exception:
        return ""


def _itunes_dt_to_date(s: str) -> str:
    if not s:
        return ""
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).date().isoformat()
    except Exception:
        return s[:10] if len(s) >= 10 else ""


def load_dim_application(conn: sqlite3.Connection) -> dict:
    conn.execute("DELETE FROM dim_application")
    sql = (
        "INSERT OR IGNORE INTO dim_application "
        "(app_id, app_name, bundle_id, package_name, platform, store_id, "
        " primary_category_iab, subcategory_iab, developer_id, developer_name, "
        " developer_country, monetization_type, has_ads, has_inapp_purchase, "
        " price, currency, content_rating, target_age_min, target_age_max, "
        " rating_avg, rating_count, install_bucket, install_count_min, "
        " install_count_max, size_bytes, current_version, min_os_version, "
        " first_release_date, last_updated_date, supported_languages_csv, "
        " privacy_policy_url, is_recommended_for_kids) "
        "VALUES (" + ",".join(["?"] * 32) + ")"
    )

    counts = {"fdroid": 0, "itunes": 0, "avazu": 0}
    seen = set()

    def fdroid_rows():
        path = tables_dir("fdroid_catalog") / "fdroid_apps.csv"
        if not path.exists():
            return
        for r in _iter_csv(path):
            pkg = r.get("packageName", "")
            if not pkg:
                continue
            app_id = f"android:{pkg}"
            if app_id in seen:
                continue
            seen.add(app_id)
            cats = (r.get("categories") or "").split("|")
            yield (
                app_id, r.get("name") or pkg, pkg, pkg, "android", "fdroid",
                cats[0] if cats else "", cats[1] if len(cats) > 1 else "",
                "", r.get("authorName", ""), "",
                "free_open_source", "false", "false",
                "0", "USD", "", "", "",
                "", "", "", "", "",
                "", r.get("suggestedVersionName", ""), "",
                _epoch_ms_to_date(r.get("added") or ""),
                _epoch_ms_to_date(r.get("lastUpdated") or ""),
                "", r.get("webSite") or "", "",
            )
            counts["fdroid"] += 1

    def itunes_rows():
        path = tables_dir("itunes_search_api") / "itunes_apps.csv"
        if not path.exists():
            return
        for r in _iter_csv(path):
            tid = r.get("trackId", "")
            if not tid:
                continue
            app_id = f"ios:{tid}"
            if app_id in seen:
                continue
            seen.add(app_id)
            yield (
                app_id, r.get("trackName", ""), r.get("bundleId", ""),
                "", "ios", "apple_app_store",
                r.get("primaryGenreName", ""),
                (r.get("genres") or "").split("|")[1] if "|" in (r.get("genres") or "") else "",
                "", r.get("sellerName", ""), "",
                "free" if (r.get("price") or "0") in ("0", "0.0", "") else "paid",
                "", "",
                r.get("price", ""), r.get("currency", ""),
                r.get("contentAdvisoryRating", ""), "", "",
                r.get("averageUserRating", ""), r.get("userRatingCount", ""),
                "", "", "",
                r.get("fileSizeBytes", ""), r.get("version", ""),
                r.get("minimumOsVersion", ""),
                _itunes_dt_to_date(r.get("releaseDate") or ""),
                _itunes_dt_to_date(r.get("currentVersionReleaseDate") or ""),
                r.get("languageCodesISO2A", ""),
                "", "false",
            )
            counts["itunes"] += 1

    def avazu_rows():
        path = tables_dir("avazu_ctr") / "avazu_train_sample.csv"
        if not path.exists():
            return
        observed: dict[str, tuple[str, str]] = {}
        for r in _iter_csv(path):
            app_id_raw = r.get("app_id", "")
            if not app_id_raw or app_id_raw in observed:
                continue
            observed[app_id_raw] = (r.get("app_category", ""), r.get("app_domain", ""))
        for app_id_raw, (cat, domain) in observed.items():
            app_id = f"avazu:{app_id_raw}"
            if app_id in seen:
                continue
            seen.add(app_id)
            yield (
                app_id, "", "", "", "unknown", "avazu_hashed",
                cat, "", "", "", "",
                "ad_supported_observed", "true", "",
                "", "", "", "", "",
                "", "", "", "", "",
                "", "", "", "", "",
                "", "", "",
            )
            counts["avazu"] += 1

    _exec_many(conn, sql, fdroid_rows())
    _exec_many(conn, sql, itunes_rows())
    _exec_many(conn, sql, avazu_rows())
    return counts


def load_dim_user_segment(conn: sqlite3.Connection) -> int:
    conn.execute("DELETE FROM dim_user_segment")
    path = tables_dir("iab_audience_taxonomy") / "iab_audience_taxonomy.csv"
    if not path.exists():
        return 0
    sql = (
        "INSERT OR IGNORE INTO dim_user_segment "
        "(segment_id, segment_path, segment_name, segment_tier, segment_type, "
        " segment_parent_id, segment_depth, iab_taxonomy_version, "
        " privacy_sensitivity, audience_size_bucket, is_deprecated, "
        " definition_doc_ref) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
    )

    def rows():
        for r in _iter_csv(path):
            seg_id = r.get("unique_id") or r.get("id") or r.get("﻿unique_id") or ""
            if not seg_id:
                continue
            tiers = [r.get(f"tier_{i}", "") for i in range(1, 5)]
            tier_max = max((i for i, v in enumerate(tiers, 1) if v), default=0)
            path_str = " > ".join(t for t in tiers if t)
            yield (
                seg_id, path_str, r.get("name", "") or (tiers[tier_max-1] if tier_max else ""),
                str(tier_max), "audience",
                r.get("parent", ""), str(tier_max),
                "1.1", "", "", "false",
                "output/documents/industry/iab_audience/audience-taxonomy-1.1.tsv",
            )
    return _exec_many(conn, sql, rows())


def load_dim_content_category(conn: sqlite3.Connection) -> int:
    conn.execute("DELETE FROM dim_content_category")
    path = tables_dir("iab_content_taxonomy") / "iab_content_taxonomy.csv"
    if not path.exists():
        return 0
    sql = (
        "INSERT OR IGNORE INTO dim_content_category "
        "(category_id, taxonomy_version, category_name, category_path, "
        " parent_category_id, category_tier, sensitivity_flag, "
        " is_deprecated, aliases_csv, description) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)"
    )

    def rows():
        for r in _iter_csv(path):
            cid = (r.get("unique_id") or r.get("id") or
                   r.get("﻿unique_id") or "")
            if not cid:
                continue
            tiers = [r.get(f"tier_{i}", "") for i in range(1, 5)]
            tier_max = max((i for i, v in enumerate(tiers, 1) if v), default=0)
            path_str = " > ".join(t for t in tiers if t)
            yield (
                cid, "3.0", r.get("name", "") or (tiers[tier_max-1] if tier_max else ""),
                path_str, r.get("parent", ""), str(tier_max),
                "", "false", "", "",
            )
    return _exec_many(conn, sql, rows())


def load_movielens(conn: sqlite3.Connection) -> dict:
    conn.execute("DELETE FROM fact_content_rating")
    conn.execute("DELETE FROM dim_content_item WHERE content_id LIKE 'ml:%'")
    conn.execute("DELETE FROM dim_user WHERE user_id LIKE 'ml_u:%'")
    ml_tables = tables_dir("movielens_small")
    movies = ml_tables / "movies.csv"
    ratings = ml_tables / "ratings.csv"
    tags = ml_tables / "tags.csv"
    if not movies.exists() or not ratings.exists():
        return {"movies": 0, "ratings": 0}

    movie_sql = (
        "INSERT OR IGNORE INTO dim_content_item "
        "(content_id, content_type, title, abstract_or_synopsis, "
        " primary_category_iab, secondary_categories_csv, language, locale, "
        " publisher_id, publisher_name, publish_ts, last_updated_ts, "
        " author_id_or_null, length_bucket, thumbnail_url, "
        " engagement_score_bucket, moderation_status, is_evergreen, "
        " has_paywall, rights_country_csv) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    def movie_rows():
        for r in _iter_csv(movies):
            mid = r.get("movieId", "")
            if not mid:
                continue
            genres = (r.get("genres") or "").split("|")
            yield (
                f"ml:{mid}", "movie", r.get("title", ""), "",
                genres[0] if genres else "",
                "|".join(genres[1:]) if len(genres) > 1 else "",
                "en", "en_US", "", "movielens", "", "",
                "", "", "", "", "approved", "true", "false", "",
            )
    movies_n = _exec_many(conn, movie_sql, movie_rows())


    rating_sql = (
        "INSERT OR IGNORE INTO fact_content_rating "
        "(user_id, content_id, ts, date_iso, rating_value, rating_scale_max, "
        " is_implicit, review_text_length, review_helpful_count, "
        " preceded_by_recommendation_id, inferred_sentiment) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)"
    )
    user_sql = ("INSERT OR IGNORE INTO dim_user "
                "(user_id, user_hash_source) VALUES (?, ?)")

    seen_users = set()
    def rating_rows():
        for r in _iter_csv(ratings):
            uid = r.get("userId", "")
            mid = r.get("movieId", "")
            ts_raw = r.get("timestamp", "")
            if not uid or not mid or not ts_raw:
                continue
            try:
                ts_dt = dt.datetime.utcfromtimestamp(int(ts_raw))
            except Exception:
                continue
            ts_iso = ts_dt.isoformat()
            date_iso = ts_dt.date().isoformat()
            user_id = f"ml_u:{uid}"
            seen_users.add(user_id)
            rating = r.get("rating", "")
            sentiment = "positive" if float(rating or 0) >= 4 else ("neutral" if float(rating or 0) >= 3 else "negative")
            yield (
                user_id, f"ml:{mid}", ts_iso, date_iso, rating, "5.0",
                "false", "0", "", "", sentiment,
            )
    ratings_n = _exec_many(conn, rating_sql, rating_rows())
    _exec_many(conn, user_sql, ((u, "movielens") for u in seen_users))

    return {"movies": movies_n, "ratings": ratings_n, "users": len(seen_users)}


def _mind_hour_bucket_to_hour_of_day(h: str) -> str:
    if not h:
        return ""
    h = h.strip().upper()
    suffix = ""
    if h.endswith("AM") or h.endswith("PM"):
        suffix = h[-2:]
        h_num = h[:-2]
    else:
        h_num = h
    try:
        n = int(h_num)
    except Exception:
        return ""
    if suffix == "AM":
        return "0" if n == 12 else str(n)
    if suffix == "PM":
        return "12" if n == 12 else str(n + 12)
    return str(n)


def load_mind(conn: sqlite3.Connection) -> dict:
    conn.execute("DELETE FROM fact_content_click WHERE content_click_id LIKE 'mind_clk:%'")
    conn.execute("DELETE FROM fact_content_impression WHERE content_impression_id LIKE 'mind_imp:%'")
    conn.execute("DELETE FROM dim_content_item WHERE content_id LIKE 'mind:%'")
    conn.execute("DELETE FROM dim_user WHERE user_id LIKE 'mind_u:%'")
    mind_tables = tables_dir("mind_news_rec")
    news = mind_tables / "mind_news.csv"
    impressions_csv = mind_tables / "mind_impressions.csv"
    if not news.exists() or not impressions_csv.exists():
        return {"news": 0, "impressions": 0, "clicks": 0}

    news_sql = (
        "INSERT OR IGNORE INTO dim_content_item "
        "(content_id, content_type, title, abstract_or_synopsis, "
        " primary_category_iab, secondary_categories_csv, language, locale, "
        " publisher_id, publisher_name, publish_ts, last_updated_ts, "
        " author_id_or_null, length_bucket, thumbnail_url, "
        " engagement_score_bucket, moderation_status, is_evergreen, "
        " has_paywall, rights_country_csv) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    def news_rows():
        for r in _iter_csv(news):
            nid = r.get("news_id", "")
            if not nid:
                continue
            yield (
                f"mind:{nid}", "news_article", r.get("title", ""),
                r.get("abstract", ""),
                r.get("cat", ""), r.get("sub_cat", ""),
                "en", "en_US", "", "msn", "", "",
                "", "", "", "", "approved", "false", "false", "US",
            )
    news_n = _exec_many(conn, news_sql, news_rows())

    imp_sql = (
        "INSERT OR IGNORE INTO fact_content_impression "
        "(content_impression_id, ts, date_iso, hour_of_day, user_id, "
        " content_id, slot_id, device_id, session_id, "
        " impression_position_rank, slate_size, recommendation_algorithm, "
        " recommendation_score_bucket, is_personalized, is_above_fold, "
        " impression_dwell_ms, preview_played_pct, is_followed_publisher) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    click_sql = (
        "INSERT OR IGNORE INTO fact_content_click "
        "(content_click_id, content_impression_id, ts, date_iso, hour_of_day, "
        " user_id, content_id, click_position_rank, time_to_click_ms, "
        " post_click_dwell_ms, post_click_action, scroll_depth_pct, "
        " is_unique_click_in_session, referring_slot_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    user_sql = ("INSERT OR IGNORE INTO dim_user "
                "(user_id, user_hash_source) VALUES (?, ?)")

    seen_users: set[str] = set()
    impressions: list[tuple] = []
    clicks: list[tuple] = []
    imp_rank: dict[str, int] = {}
    for r in _iter_csv(impressions_csv):
        imp_id_raw = r.get("imp_id", "")
        user_id_raw = r.get("user_id", "")
        nid = r.get("news_id", "")
        click_label = r.get("click", "")
        if not imp_id_raw or not user_id_raw or not nid:
            continue
        hour_of_day = _mind_hour_bucket_to_hour_of_day(r.get("hour", ""))
        user_id = f"mind_u:{user_id_raw}"
        seen_users.add(user_id)
        rank = imp_rank.get(imp_id_raw, 0) + 1
        imp_rank[imp_id_raw] = rank
        cimp_id = f"mind_imp:{imp_id_raw}:{nid}"
        impressions.append((
            cimp_id, None, None, hour_of_day, user_id,
            f"mind:{nid}", None, None, imp_id_raw,
            str(rank), None, "msn_personalized_ranker",
            None, "true", None, None, None, "false",
        ))
        if click_label == "1":
            clicks.append((
                f"mind_clk:{imp_id_raw}:{nid}", cimp_id, None, None, hour_of_day,
                user_id, f"mind:{nid}", str(rank), None, None,
                "open_article", None, "true", None,
            ))
    impressions_n = _exec_many(conn, imp_sql, iter(impressions))
    clicks_n = _exec_many(conn, click_sql, iter(clicks))
    _exec_many(conn, user_sql, ((u, "mind_news") for u in seen_users))

    return {"news": news_n, "impressions": impressions_n, "clicks": clicks_n,
            "users": len(seen_users)}


def load_esci(conn: sqlite3.Connection) -> dict:
    conn.execute("DELETE FROM bridge_query_result")
    conn.execute("DELETE FROM dim_search_query")
    conn.execute("DELETE FROM dim_content_item WHERE content_id LIKE 'esci:%'")
    csv_path = tables_dir("amazon_query_product") / "esci_examples.csv"
    if not csv_path.exists():
        return {"queries": 0, "bridge": 0, "products": 0}

    query_sql = (
        "INSERT OR IGNORE INTO dim_search_query "
        "(query_id, normalized_query_text, raw_query_text, query_locale, "
        " query_length_chars, query_token_count, query_intent_type, "
        " query_type, has_brand_term, has_misspelling, has_app_name, "
        " has_long_tail_modifier, query_frequency_bucket, is_sensitive_query, "
        " first_observed_at, last_observed_at, dominant_result_category_iab) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    product_sql = (
        "INSERT OR IGNORE INTO dim_content_item "
        "(content_id, content_type, title, abstract_or_synopsis, "
        " primary_category_iab, secondary_categories_csv, language, locale, "
        " publisher_id, publisher_name, publish_ts, last_updated_ts, "
        " author_id_or_null, length_bucket, thumbnail_url, "
        " engagement_score_bucket, moderation_status, is_evergreen, "
        " has_paywall, rights_country_csv) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    )
    bridge_sql = (
        "INSERT OR IGNORE INTO bridge_query_result "
        "(query_id, content_id, rank, esci_label, relevance_score, "
        " is_sponsored, is_clicked, post_click_dwell_ms, "
        " bm25_score_bucket, vector_similarity_bucket) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)"
    )

    queries_seen: dict[str, dict] = {}
    products_seen: set[str] = set()
    bridge_rows = []
    rank_counter: dict[str, int] = {}

    for r in _iter_csv(csv_path):
        qid = r.get("query_id", "")
        pid = r.get("product_id", "")
        if not qid or not pid:
            continue
        q_text = r.get("query", "")
        locale = r.get("product_locale", "")
        if qid not in queries_seen:
            queries_seen[qid] = {
                "raw": q_text, "locale": locale,
            }
        rank = rank_counter.get(qid, 0) + 1
        rank_counter[qid] = rank
        bridge_rows.append((
            qid, f"esci:{pid}", str(rank), r.get("esci_label", ""),
            "", "false", "", "", "", "",
        ))
        if pid not in products_seen:
            products_seen.add(pid)

    def query_rows():
        for qid, meta in queries_seen.items():
            txt = meta["raw"]
            yield (
                qid, txt.lower(), txt, meta["locale"],
                str(len(txt)), str(len(txt.split())),
                "", "shopping", "", "", "", "", "", "false",
                "", "", "",
            )
    queries_n = _exec_many(conn, query_sql, query_rows())

    def product_rows():
        for pid in products_seen:
            yield (
                f"esci:{pid}", "product", "", "", "shopping", "", "",
                "", "", "amazon", "", "", "", "", "", "", "approved",
                "false", "false", "",
            )
    products_n = _exec_many(conn, product_sql, product_rows())

    bridge_n = _exec_many(conn, bridge_sql, iter(bridge_rows))
    return {"queries": queries_n, "bridge": bridge_n, "products": products_n}


def load_avazu(conn: sqlite3.Connection) -> dict:
    conn.execute("DELETE FROM fact_ad_click WHERE click_id LIKE 'avazu_clk:%'")
    conn.execute("DELETE FROM fact_ad_impression WHERE impression_id LIKE 'avazu_imp:%'")
    conn.execute("DELETE FROM dim_ad_slot WHERE slot_id LIKE 'avazu_s:%'")
    conn.execute("DELETE FROM dim_device WHERE device_id LIKE 'avazu_d:%'")
    conn.execute("DELETE FROM dim_user WHERE user_id LIKE 'avazu_u:%'")
    csv_path = tables_dir("avazu_ctr") / "avazu_train_sample.csv"
    if not csv_path.exists():
        return {"impressions": 0, "clicks": 0}

    imp_sql = (
        "INSERT OR IGNORE INTO fact_ad_impression "
        "(impression_id, ts, date_iso, hour_of_day, app_id, slot_id, user_id, "
        " creative_id, campaign_id, advertiser_id, device_id, geo_id, "
        " session_id, request_id, auction_id, placement_position_rank, "
        " floor_price, bid_price, win_price, currency, fill_status, "
        " creative_format, impression_type, viewability_pct, latency_ms, "
        " referrer_domain, user_agent_hash, frequency_count_in_session, "
        " frequency_count_in_day, brand_safety_score, is_invalid_traffic_flag, "
        " att_status_at_event, consent_personalization) "
        "VALUES (" + ",".join(["?"] * 33) + ")"
    )
    click_sql = (
        "INSERT OR IGNORE INTO fact_ad_click "
        "(click_id, impression_id, ts, date_iso, hour_of_day, user_id, "
        " app_id, creative_id, campaign_id, click_position_x, "
        " click_position_y, time_to_click_ms, destination_url, click_type, "
        " is_unique_click_in_session, post_click_action, "
        " attribution_window_days, referring_slot_id, click_cpc_paid, "
        " currency, is_invalid_traffic_flag, bounce_dwell_ms) "
        "VALUES (" + ",".join(["?"] * 22) + ")"
    )
    slot_sql = ("INSERT OR IGNORE INTO dim_ad_slot "
                "(slot_id, site_id, site_domain, site_category_iab, "
                " app_id_or_null, placement_name, placement_type, banner_pos, "
                " format, width_px, height_px, video_min_duration, "
                " video_max_duration, device_type, supported_formats_csv, "
                " floor_price, floor_currency, viewability_avg_pct, "
                " is_secure, allow_video, allow_native) "
                "VALUES (" + ",".join(["?"] * 21) + ")")
    device_sql = ("INSERT OR IGNORE INTO dim_device "
                  "(device_id, device_brand, device_model, "
                  " device_marketing_name, os_family, os_version_major, "
                  " os_version_minor, os_version_patch, screen_width_px, "
                  " screen_height_px, screen_density_ppi, device_form_factor, "
                  " device_price_bucket, supports_javascript, supports_video, "
                  " supports_webgl, supports_idfa, default_carrier_name, "
                  " default_network_type, default_language, release_year) "
                  "VALUES (" + ",".join(["?"] * 21) + ")")
    user_sql = ("INSERT OR IGNORE INTO dim_user "
                "(user_id, user_hash_source) VALUES (?, ?)")
    geo_sql = ("INSERT OR IGNORE INTO dim_geography "
               "(geo_id, country_iso2, country_name) VALUES (?,?,?)")

    seen_slots: set[str] = set()
    seen_devices: set[str] = set()
    seen_users: set[str] = set()

    impressions = []
    clicks = []
    slots = []
    devices = []

    for row_idx, r in enumerate(_iter_csv(csv_path)):
        hour_bucket = r.get("hour", "")
        imp_id = f"avazu_imp:{row_idx}"

        device_id_raw = r.get("device_id", "")
        device_ip = r.get("device_ip", "")
        device_model = r.get("device_model", "")
        slot_id_raw = r.get("site_id", "")
        app_id_raw = r.get("app_id", "")
        user_id = f"avazu_u:{_short_hash(device_id_raw + device_ip)}"
        seen_users.add(user_id)

        slot_id = f"avazu_s:{slot_id_raw}"
        if slot_id not in seen_slots:
            seen_slots.add(slot_id)
            try:
                banner_pos = int(r.get("banner_pos") or 0)
            except ValueError:
                banner_pos = 0
            slots.append((
                slot_id, slot_id_raw, r.get("site_domain", ""),
                r.get("site_category", ""), f"avazu:{app_id_raw}",
                "", "banner", banner_pos,
                "banner", "", "", "", "",
                r.get("device_type", ""), "", "", "USD", "", "true", "false", "false",
            ))

        device_key = f"avazu_d:{_short_hash(device_model + device_id_raw)}"
        if device_key not in seen_devices:
            seen_devices.add(device_key)
            devices.append((
                device_key, "", device_model, "", "", "", "", "",
                "", "", "", "", "", "", "", "", "", "", "",
                "", "",
            ))

        app_id = f"avazu:{app_id_raw}"
        impressions.append((
            imp_id, None, None, hour_bucket, app_id, slot_id, user_id,
            None, None, None, device_key, None,
            None, None, None, None,
            None, None, None, "USD", "filled",
            "banner", "standard", None, None,
            r.get("site_domain", ""), None,
            None, None, None, "false", None, None,
        ))
        if r.get("click") == "1":
            clicks.append((
                f"avazu_clk:{row_idx}", imp_id, None, None, hour_bucket, user_id,
                app_id, None, None, None, None, None, None, "click", None,
                None, None, slot_id, None, "USD", "false", None,
            ))

    _exec_many(conn, slot_sql, iter(slots))
    _exec_many(conn, device_sql, iter(devices))
    _exec_many(conn, user_sql, ((u, "avazu") for u in seen_users))
    imp_n = _exec_many(conn, imp_sql, iter(impressions))
    click_n = _exec_many(conn, click_sql, iter(clicks))
    return {
        "impressions": imp_n, "clicks": click_n,
        "slots": len(seen_slots), "devices": len(seen_devices),
        "users": len(seen_users),
    }


def main() -> int:
    if not DB_PATH.exists():
        print(f"[load_sqlite] sqlite DB not found at {DB_PATH}", flush=True)
        return 2

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA journal_mode = WAL")

    results = {}
    print("[load_sqlite] dim_date ...", flush=True)
    results["dim_date"] = load_dim_date(conn)
    print(f"  -> {results['dim_date']} rows")

    print("[load_sqlite] dim_application (fdroid + itunes + avazu) ...", flush=True)
    results["dim_application"] = load_dim_application(conn)
    print(f"  -> {results['dim_application']}")

    print("[load_sqlite] dim_user_segment (iab audience) ...", flush=True)
    results["dim_user_segment"] = load_dim_user_segment(conn)
    print(f"  -> {results['dim_user_segment']} rows")

    print("[load_sqlite] dim_content_category (iab content) ...", flush=True)
    results["dim_content_category"] = load_dim_content_category(conn)
    print(f"  -> {results['dim_content_category']} rows")

    print("[load_sqlite] movielens (movies + ratings) ...", flush=True)
    results["movielens"] = load_movielens(conn)
    print(f"  -> {results['movielens']}")

    print("[load_sqlite] mind (news + impressions + clicks) ...", flush=True)
    results["mind"] = load_mind(conn)
    print(f"  -> {results['mind']}")

    print("[load_sqlite] esci (queries + bridge + products) ...", flush=True)
    results["esci"] = load_esci(conn)
    print(f"  -> {results['esci']}")

    print("[load_sqlite] avazu (impressions + clicks + slots + devices) ...", flush=True)
    results["avazu"] = load_avazu(conn)
    print(f"  -> {results['avazu']}")

    conn.close()
    print("\n[load_sqlite] summary:")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
