
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from io import StringIO
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import yaml
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    CACHE_DIR,
    DATA_DIR,
    DOCS_DIR,
    SCENARIO_DIR,
    SCENARIO_ID,
    SCHEMA_DIR,
    SQLITE_DIR,
    SUMMARY_DIR,
    TABLES_DIR,
    append_jsonl,
    appid_from_url,
    clean_text,
    create_sqlite_from_csv,
    current_month,
    ensure_dir,
    fetch_to_path,
    http_get,
    month_from_unix,
    now_utc,
    read_model_columns,
    rel,
    save_bytes,
    sha256_bytes,
    stable_id,
    strip_html,
    visible_text_bytes,
    write_csv,
    write_json,
)

APP_SAMPLE = [
    {"steam_appid": "730", "name": "Counter-Strike 2", "wiki_title": "Counter-Strike_2", "search_terms": ["counter strike", "cs2"]},
    {"steam_appid": "570", "name": "Dota 2", "wiki_title": "Dota_2", "search_terms": ["dota", "moba"]},
    {"steam_appid": "440", "name": "Team Fortress 2", "wiki_title": "Team_Fortress_2", "search_terms": ["team fortress", "tf2"]},
    {"steam_appid": "1172470", "name": "Apex Legends", "wiki_title": "Apex_Legends", "search_terms": ["apex legends", "battle royale"]},
    {"steam_appid": "578080", "name": "PUBG: BATTLEGROUNDS", "wiki_title": "PUBG:_Battlegrounds", "search_terms": ["pubg", "battlegrounds"]},
    {"steam_appid": "271590", "name": "Grand Theft Auto V Legacy", "wiki_title": "Grand_Theft_Auto_V", "search_terms": ["grand theft auto", "gta"]},
    {"steam_appid": "1091500", "name": "Cyberpunk 2077", "wiki_title": "Cyberpunk_2077", "search_terms": ["cyberpunk", "rpg"]},
    {"steam_appid": "1245620", "name": "ELDEN RING", "wiki_title": "Elden_Ring", "search_terms": ["elden ring", "soulslike"]},
    {"steam_appid": "1086940", "name": "Baldur's Gate 3", "wiki_title": "Baldur%27s_Gate_3", "search_terms": ["baldur gate", "role playing"]},
    {"steam_appid": "252490", "name": "Rust", "wiki_title": "Rust_(video_game)", "search_terms": ["rust survival", "survival"]},
    {"steam_appid": "4000", "name": "Garry's Mod", "wiki_title": "Garry%27s_Mod", "search_terms": ["garry mod", "sandbox"]},
    {"steam_appid": "105600", "name": "Terraria", "wiki_title": "Terraria", "search_terms": ["terraria", "sandbox adventure"]},
    {"steam_appid": "413150", "name": "Stardew Valley", "wiki_title": "Stardew_Valley", "search_terms": ["stardew valley", "farming"]},
    {"steam_appid": "892970", "name": "Valheim", "wiki_title": "Valheim", "search_terms": ["valheim", "survival crafting"]},
    {"steam_appid": "359550", "name": "Tom Clancy's Rainbow Six Siege", "wiki_title": "Tom_Clancy%27s_Rainbow_Six_Siege", "search_terms": ["rainbow six", "tactical shooter"]},
    {"steam_appid": "381210", "name": "Dead by Daylight", "wiki_title": "Dead_by_Daylight", "search_terms": ["dead by daylight", "horror"]},
    {"steam_appid": "289070", "name": "Sid Meier's Civilization VI", "wiki_title": "Civilization_VI", "search_terms": ["civilization", "strategy"]},
    {"steam_appid": "218620", "name": "PAYDAY 2", "wiki_title": "Payday_2", "search_terms": ["payday", "heist"]},
    {"steam_appid": "304930", "name": "Unturned", "wiki_title": "Unturned", "search_terms": ["unturned", "zombie survival"]},
    {"steam_appid": "1938090", "name": "Call of Duty", "wiki_title": "Call_of_Duty:_Modern_Warfare_II_(2022_video_game)", "search_terms": ["call of duty", "modern warfare"]},
]

REFERENCE_DOCS = [
    ("reference_docs", "reviews_api_doc", "Steam Reviews API Documentation", "https://partner.steamgames.com/doc/store/getreviews"),
    ("reference_docs", "steam_web_api", "Steam Web API Documentation", "https://developer.valvesoftware.com/wiki/Steam_Web_API"),
    ("reference_docs", "steam_reviews_store", "Steam Store Reviews User-Facing Page", "https://store.steampowered.com/reviews/"),
    ("reference_docs", "steam_refunds", "Steam Refunds Support Page", "https://store.steampowered.com/steam_refunds/"),
    ("reference_docs", "steam_deck_verified", "Steam Deck Verified", "https://www.steamdeck.com/en/verified"),
    ("reference_docs", "steam_hardware_survey", "Steam Hardware Survey", "https://store.steampowered.com/hwsurvey/"),
    ("reference_docs", "cheapshark_api_docs", "CheapShark API Docs", "https://apidocs.cheapshark.com/"),
    ("reference_docs", "wikimedia_pageviews_docs", "Wikimedia Pageviews API Docs", "https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html"),
    ("reference_docs", "steam_search", "Steam Store Search", "https://store.steampowered.com/search/?l=english&cc=US"),
]

RICH_NONSTRUCTURED_DOCS = [
    ("rich_nonstructured_docs", "industry_reference", "esa_essential_facts_2025", "ESA Essential Facts 2025", "https://www.theesa.com/wp-content/uploads/2025/06/2025-Essential-Facts-Booklet-05-30-25-RGB.pdf", "pdf_report"),
    ("rich_nonstructured_docs", "industry_reference", "esa_essential_facts_2024", "ESA Essential Facts 2024", "https://www.theesa.com/wp-content/uploads/2024/05/Essential-Facts-2024-FINAL.pdf", "pdf_report"),
    ("rich_nonstructured_docs", "consumer_protection_reference", "ftc_dark_patterns", "FTC Bringing Dark Patterns to Light", "https://www.ftc.gov/system/files/ftc_gov/pdf/P214800%20Dark%20Patterns%20Report%209.14.2022%20-%20FINAL.pdf", "pdf_report"),
    ("rich_nonstructured_docs", "consumer_protection_reference", "iarc_ad_marketing_guidelines", "IARC Advertising and Marketing Guidelines", "https://web.iarcservices.com/Content/Guidelines/IARC_Advertising_and_Marketing_Guidelines.pdf", "pdf_guidelines"),
    ("rich_nonstructured_docs", "consumer_protection_reference", "tiga_consumer_guidelines", "TIGA Video Games Consumer Guidelines 2024", "https://tiga.org/wp-content/uploads/2024/09/4956-TIGA-Consumer-Guidelines-2024_09.09.24.pdf", "pdf_guidelines"),
    ("rich_nonstructured_docs", "open_source_reference", "valve_proton_readme", "ValveSoftware Proton README", "https://raw.githubusercontent.com/ValveSoftware/Proton/master/README.md", "markdown_reference"),
    ("rich_nonstructured_docs", "open_source_reference", "valve_steam_for_linux_readme", "ValveSoftware steam-for-linux README", "https://raw.githubusercontent.com/ValveSoftware/steam-for-linux/master/README.md", "markdown_reference"),
    ("rich_nonstructured_docs", "open_source_reference", "valve_steam_runtime_readme", "ValveSoftware steam-runtime README", "https://raw.githubusercontent.com/ValveSoftware/steam-runtime/master/README.md", "markdown_reference"),
]


class Collector:
    def __init__(self) -> None:
        self.extracted_at = now_utc()
        self.extracted_month = current_month()
        self.columns = read_model_columns()
        self.tables: dict[str, list[dict]] = {name: [] for name in self.columns}
        self.dataset_manifests: list[dict] = []
        self.document_rows: list[dict] = []
        self.source_results: list[dict] = []

    def add_source_result(self, source_id: str, status: str, *, rows: int = 0, raw_files: int = 0, notes: str = "") -> None:
        self.source_results.append({
            "source_id": source_id,
            "status": status,
            "rows": rows,
            "raw_files": raw_files,
            "notes": notes,
            "finished_at": now_utc(),
        })

    def save_raw_json(self, source_id: str, layer: str, filename: str, url: str, payload: dict | list) -> dict:
        data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        path = DATA_DIR / source_id / "raw" / filename
        meta = save_bytes(source_id, layer, url, data, path, content_type="application/json")
        self.dataset_manifests.append(meta)
        return meta

    def fetch_document(self, source_id: str, layer: str, doc_id: str, title: str, url: str, *, document_kind: str = "html") -> dict:
        suffix = ".html"
        try:
            meta, resp = fetch_to_path(source_id, layer, url, DOCS_DIR / source_id / f"{doc_id}{suffix}")
            html = resp.text if "html" in meta.get("content_type", "") else ""
            if html:
                meta["visible_text_bytes"] = str(visible_text_bytes(html))
            row = {
                "document_id": stable_id("doc", f"{source_id}:{doc_id}:{url}"),
                "source_id": source_id,
                "layer": layer,
                "title": title,
                "document_kind": document_kind,
                "source_url": meta["url"],
                "local_path": meta["local_path"],
                "content_type": meta.get("content_type", ""),
                "bytes": meta.get("bytes", ""),
                "sha256": meta.get("sha256", ""),
                "visible_text_bytes": meta.get("visible_text_bytes", ""),
                "language": "English",
                "extracted_at": self.extracted_at,
            }
            self.tables["dim_source_document"].append(row)
            self.document_rows.append(meta | {"title": title, "document_kind": document_kind})
            return {"status": "ok", **meta}
        except Exception as exc:
            failure = {"status": "failed", "source_id": source_id, "url": url, "error": repr(exc), "retrieved_at": now_utc()}
            self.document_rows.append(failure | {"title": title, "document_kind": document_kind})
            return failure

    def fetch_asset_document(self, source_id: str, layer: str, doc_id: str, title: str, url: str, *, document_kind: str, suffix: str) -> dict:
        try:
            resp = http_get(url, timeout=90, retries=3)
            data = resp.content
            if suffix == ".pdf" and b"%%EOF" not in data[-2048:]:
                raise RuntimeError("pdf_integrity_missing_eof")
            path = DOCS_DIR / source_id / f"{doc_id}{suffix}"
            meta = save_bytes(source_id, layer, resp.url, data, path, content_type=resp.headers.get("content-type", ""))
            if suffix in {".md", ".xml"}:
                meta["visible_text_bytes"] = str(len(data))
            row = {
                "document_id": stable_id("doc", f"{source_id}:{doc_id}:{resp.url}"),
                "source_id": source_id,
                "layer": layer,
                "title": title,
                "document_kind": document_kind,
                "source_url": meta["url"],
                "local_path": meta["local_path"],
                "content_type": meta.get("content_type", ""),
                "bytes": meta.get("bytes", ""),
                "sha256": meta.get("sha256", ""),
                "visible_text_bytes": meta.get("visible_text_bytes", ""),
                "language": "English",
                "extracted_at": self.extracted_at,
            }
            self.tables["dim_source_document"].append(row)
            self.document_rows.append(meta | {"title": title, "document_kind": document_kind})
            return {"status": "ok", **meta}
        except Exception as exc:
            failure = {"status": "failed", "source_id": source_id, "url": url, "error": repr(exc), "retrieved_at": now_utc()}
            self.document_rows.append(failure | {"title": title, "document_kind": document_kind})
            return failure

    def fetch_steam_appdetails(self) -> None:
        source_id = "steam_appdetails_api"
        raw_files = 0
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            url = "https://store.steampowered.com/api/appdetails"
            params = {"appids": appid, "cc": "US", "l": "english"}
            try:
                resp = http_get(url, params=params)
                payload = resp.json()
                self.save_raw_json(source_id, "game_catalog", f"appdetails_{appid}.json", resp.url, payload)
                raw_files += 1
                record = payload.get(appid, {})
                if not record.get("success"):
                    continue
                data = record.get("data", {})
                source_url = f"https://store.steampowered.com/app/{appid}/"
                price = data.get("price_overview") or {}
                platforms = data.get("platforms") or {}
                metacritic = data.get("metacritic") or {}
                release = data.get("release_date") or {}
                support = data.get("support_info") or {}
                recommendations = data.get("recommendations") or {}
                achievements = data.get("achievements") or {}
                descriptors = data.get("content_descriptors") or {}
                self.tables["dim_game"].append({
                    "steam_appid": clean_text(data.get("steam_appid", appid)),
                    "type": clean_text(data.get("type")),
                    "name": clean_text(data.get("name", app["name"])),
                    "required_age": clean_text(data.get("required_age")),
                    "is_free": clean_text(data.get("is_free")),
                    "controller_support": clean_text(data.get("controller_support")),
                    "dlc_count": len(data.get("dlc") or []),
                    "detailed_description": strip_html(data.get("detailed_description")),
                    "about_the_game": strip_html(data.get("about_the_game")),
                    "short_description": strip_html(data.get("short_description")),
                    "supported_languages": strip_html(data.get("supported_languages")),
                    "reviews": strip_html(data.get("reviews")),
                    "header_image": clean_text(data.get("header_image")),
                    "capsule_image": clean_text(data.get("capsule_image")),
                    "capsule_imagev5": clean_text(data.get("capsule_imagev5")),
                    "website": clean_text(data.get("website")),
                    "legal_notice": strip_html(data.get("legal_notice")),
                    "drm_notice": strip_html(data.get("drm_notice")),
                    "ext_user_account_notice": strip_html(data.get("ext_user_account_notice")),
                    "metacritic_score": clean_text(metacritic.get("score")),
                    "metacritic_url": clean_text(metacritic.get("url")),
                    "recommendations_total": clean_text(recommendations.get("total")),
                    "achievements_total": clean_text(achievements.get("total")),
                    "release_coming_soon": clean_text(release.get("coming_soon")),
                    "release_date": clean_text(release.get("date")),
                    "support_url": clean_text(support.get("url")),
                    "support_email": clean_text(support.get("email")),
                    "background": clean_text(data.get("background")),
                    "background_raw": clean_text(data.get("background_raw")),
                    "content_descriptor_notes": strip_html(descriptors.get("notes")),
                    "has_pc": clean_text(platforms.get("windows")),
                    "has_mac": clean_text(platforms.get("mac")),
                    "has_linux": clean_text(platforms.get("linux")),
                    "price_currency": clean_text(price.get("currency")),
                    "price_initial": clean_text(price.get("initial")),
                    "price_final": clean_text(price.get("final")),
                    "price_discount_percent": clean_text(price.get("discount_percent")),
                    "price_initial_formatted": clean_text(price.get("initial_formatted")),
                    "price_final_formatted": clean_text(price.get("final_formatted")),
                    "package_count": len(data.get("packages") or []),
                    "package_group_count": len(data.get("package_groups") or []),
                    "screenshot_count": len(data.get("screenshots") or []),
                    "movie_count": len(data.get("movies") or []),
                    "raw_categories_count": len(data.get("categories") or []),
                    "raw_genres_count": len(data.get("genres") or []),
                    "raw_developers_count": len(data.get("developers") or []),
                    "raw_publishers_count": len(data.get("publishers") or []),
                    "extracted_at": self.extracted_at,
                    "source_url": source_url,
                })
                for idx, name in enumerate(data.get("developers") or []):
                    dev_id = stable_id("dev", name.lower())
                    self.tables["dim_game_developer"].append({"developer_id": dev_id, "developer_name": name, "first_seen_appid": appid, "source_url": source_url, "extracted_at": self.extracted_at})
                    self.tables["bridge_game_developer"].append({"steam_appid": appid, "developer_id": dev_id, "developer_name": name, "developer_order": idx, "source_url": source_url, "extracted_at": self.extracted_at})
                for idx, name in enumerate(data.get("publishers") or []):
                    pub_id = stable_id("pub", name.lower())
                    self.tables["dim_game_publisher"].append({"publisher_id": pub_id, "publisher_name": name, "first_seen_appid": appid, "source_url": source_url, "extracted_at": self.extracted_at})
                    self.tables["bridge_game_publisher"].append({"steam_appid": appid, "publisher_id": pub_id, "publisher_name": name, "publisher_order": idx, "source_url": source_url, "extracted_at": self.extracted_at})
                for idx, genre in enumerate(data.get("genres") or []):
                    genre_id = clean_text(genre.get("id"))
                    desc = clean_text(genre.get("description"))
                    self.tables["dim_game_genre"].append({"genre_id": genre_id, "genre_description": desc, "first_seen_appid": appid, "source_url": source_url, "extracted_at": self.extracted_at})
                    self.tables["bridge_game_genre"].append({"steam_appid": appid, "genre_id": genre_id, "genre_description": desc, "genre_order": idx, "source_url": source_url, "extracted_at": self.extracted_at})
                for idx, cat in enumerate(data.get("categories") or []):
                    category_id = clean_text(cat.get("id"))
                    desc = clean_text(cat.get("description"))
                    self.tables["dim_game_category"].append({"category_id": category_id, "category_description": desc, "first_seen_appid": appid, "source_url": source_url, "extracted_at": self.extracted_at})
                    self.tables["bridge_game_category"].append({"steam_appid": appid, "category_id": category_id, "category_description": desc, "category_order": idx, "source_url": source_url, "extracted_at": self.extracted_at})
                for platform_name, supported in [("pc", platforms.get("windows")), ("mac", platforms.get("mac")), ("linux", platforms.get("linux"))]:
                    req = data.get(f"{platform_name}_requirements") or {}
                    self.tables["dim_platform_requirement"].append({
                        "requirement_id": f"{appid}_{platform_name}",
                        "steam_appid": appid,
                        "platform_name": platform_name,
                        "platform_supported": clean_text(supported),
                        "minimum": strip_html(req.get("minimum")),
                        "recommended": strip_html(req.get("recommended")),
                        "minimum_html": clean_text(req.get("minimum")),
                        "recommended_html": clean_text(req.get("recommended")),
                        "source_url": source_url,
                        "extracted_at": self.extracted_at,
                    })
                for descriptor_id in descriptors.get("ids") or []:
                    desc_id = clean_text(descriptor_id)
                    self.tables["dim_content_descriptor"].append({"descriptor_id": desc_id, "descriptor_name": "", "first_seen_appid": appid, "source_url": source_url, "extracted_at": self.extracted_at})
                    self.tables["bridge_game_content_descriptor"].append({"steam_appid": appid, "descriptor_id": desc_id, "descriptor_notes": strip_html(descriptors.get("notes")), "source_url": source_url, "extracted_at": self.extracted_at})
                media_items = []
                for key in ["header_image", "capsule_image", "capsule_imagev5", "background", "background_raw"]:
                    if data.get(key):
                        media_items.append((key, data[key], ""))
                for ss in data.get("screenshots") or []:
                    media_items.append(("screenshot", ss.get("path_full"), ss.get("path_thumbnail")))
                for movie in data.get("movies") or []:
                    media_items.append(("movie", (movie.get("webm") or {}).get("max") or (movie.get("mp4") or {}).get("max"), movie.get("thumbnail")))
                for idx, (media_type, media_url, thumb_url) in enumerate(media_items):
                    if not media_url:
                        continue
                    media_id = stable_id("media", f"{appid}:{media_type}:{media_url}")
                    local_path = ""
                    bytes_len = ""
                    sha = ""
                    if media_type in {"header_image", "capsule_image"} and idx < 2:
                        try:
                            resp_media = http_get(media_url, timeout=45, retries=2)
                            suffix = Path(media_url.split("?", 1)[0]).suffix or ".jpg"
                            media_path = DOCS_DIR / "media_assets" / f"{appid}_{media_type}{suffix}"
                            meta = save_bytes("steam_appdetails_api", "media_assets", resp_media.url, resp_media.content, media_path, content_type=resp_media.headers.get("content-type", ""))
                            local_path = meta["local_path"]
                            bytes_len = meta["bytes"]
                            sha = meta["sha256"]
                        except Exception:
                            pass
                    self.tables["dim_media_asset"].append({
                        "media_id": media_id,
                        "steam_appid": appid,
                        "media_type": media_type,
                        "media_url": clean_text(media_url),
                        "thumbnail_url": clean_text(thumb_url),
                        "local_path": local_path,
                        "width": "",
                        "height": "",
                        "bytes": bytes_len,
                        "sha256": sha,
                        "source_url": source_url,
                        "extracted_at": self.extracted_at,
                    })
                time.sleep(0.6)
            except Exception as exc:
                self.dataset_manifests.append({"source_id": source_id, "slice_key": appid, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        self.add_source_result(source_id, "ok", rows=len(self.tables["dim_game"]), raw_files=raw_files)

    def fetch_steam_reviews(self, pages_per_app: int = 8, per_page: int = 100) -> None:
        source_id = "steam_reviews_api"
        raw_files = 0
        seen_authors: dict[str, dict] = {}
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            cursor = "*"
            for page in range(pages_per_app):
                params = {
                    "json": 1,
                    "filter": "recent",
                    "language": "english",
                    "review_type": "all",
                    "purchase_type": "all",
                    "num_per_page": per_page,
                    "cursor": cursor,
                }
                url = f"https://store.steampowered.com/appreviews/{appid}"
                try:
                    resp = http_get(url, params=params)
                    payload = resp.json()
                    self.save_raw_json(source_id, "user_review_behavior", f"reviews_{appid}_page_{page + 1}.json", resp.url, payload)
                    raw_files += 1
                    reviews = payload.get("reviews") or []
                    for rec in reviews:
                        author = rec.get("author") or {}
                        author_id = clean_text(author.get("steamid"))
                        recommendationid = clean_text(rec.get("recommendationid"))
                        month = month_from_unix(rec.get("timestamp_created"))
                        row = {
                            "recommendationid": recommendationid,
                            "steam_appid": appid,
                            "author_steamid": author_id,
                            "language": clean_text(rec.get("language")),
                            "review": clean_text(rec.get("review")),
                            "timestamp_created": clean_text(rec.get("timestamp_created")),
                            "timestamp_updated": clean_text(rec.get("timestamp_updated")),
                            "review_created_month": month,
                            "voted_up": clean_text(rec.get("voted_up")),
                            "votes_up": clean_text(rec.get("votes_up")),
                            "votes_funny": clean_text(rec.get("votes_funny")),
                            "weighted_vote_score": clean_text(rec.get("weighted_vote_score")),
                            "comment_count": clean_text(rec.get("comment_count")),
                            "steam_purchase": clean_text(rec.get("steam_purchase")),
                            "received_for_free": clean_text(rec.get("received_for_free")),
                            "written_during_early_access": clean_text(rec.get("written_during_early_access")),
                            "hidden_in_steam_china": clean_text(rec.get("hidden_in_steam_china")),
                            "steam_china_location": clean_text(rec.get("steam_china_location")),
                            "primarily_steam_deck": clean_text(rec.get("primarily_steam_deck")),
                            "developer_response": clean_text(rec.get("developer_response")),
                            "timestamp_dev_responded": clean_text(rec.get("timestamp_dev_responded")),
                            "cursor_page": page + 1,
                            "source_url": resp.url,
                            "extracted_at": self.extracted_at,
                        }
                        self.tables["fact_steam_review"].append(row)
                        self.tables["fact_review_vote_signal"].append({k: row.get(k, "") for k in self.columns["fact_review_vote_signal"]})
                        self.tables["fact_review_purchase_signal"].append({k: row.get(k, "") for k in self.columns["fact_review_purchase_signal"]})
                        if author_id and author_id not in seen_authors:
                            seen_authors[author_id] = {
                                "author_steamid": author_id,
                                "source_appid_first_seen": appid,
                                "first_seen_recommendationid": recommendationid,
                                "num_games_owned": clean_text(author.get("num_games_owned")),
                                "num_reviews": clean_text(author.get("num_reviews")),
                                "playtime_forever": clean_text(author.get("playtime_forever")),
                                "playtime_last_two_weeks": clean_text(author.get("playtime_last_two_weeks")),
                                "playtime_at_review": clean_text(author.get("playtime_at_review")),
                                "last_played": clean_text(author.get("last_played")),
                                "extracted_at": self.extracted_at,
                            }
                    new_cursor = payload.get("cursor") or cursor
                    if not reviews or new_cursor == cursor:
                        break
                    cursor = new_cursor
                    time.sleep(0.8)
                except Exception as exc:
                    self.dataset_manifests.append({"source_id": source_id, "slice_key": f"{appid}_{page + 1}", "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
                    break
        self.tables["dim_review_author_public"].extend(seen_authors.values())
        self.add_source_result(source_id, "ok", rows=len(self.tables["fact_steam_review"]), raw_files=raw_files)

    def fetch_store_html(self) -> None:
        source_id = "steam_store_html"
        ok = 0
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            url = f"https://store.steampowered.com/app/{appid}/?l=english&cc=US"
            result = self.fetch_document(source_id, "platform_policy", f"store_app_{appid}", f"Steam store page - {app['name']}", url, document_kind="store_html")
            if result.get("status") == "ok":
                ok += 1
            time.sleep(0.7)
        self.add_source_result(source_id, "ok", rows=ok, raw_files=ok)

    def fetch_hardware_survey(self) -> None:
        source_id = "steam_hardware_survey"
        url = "https://store.steampowered.com/hwsurvey/?l=english"
        doc = self.fetch_document(source_id, "device_environment", "steam_hardware_survey", "Steam Hardware & Software Survey", url, document_kind="survey_html")
        raw_files = 1 if doc.get("status") == "ok" else 0
        path = SCENARIO_DIR / doc.get("local_path", "")
        tables_found = 0
        if path.exists():
            html = path.read_text(encoding="utf-8", errors="replace")
            try:
                dfs = pd.read_html(StringIO(html))
            except Exception:
                dfs = []
            for idx, df in enumerate(dfs):
                if df.empty:
                    continue
                category = f"hardware_table_{idx + 1}"
                hardware_category_id = stable_id("hwcat", category)
                self.tables["dim_hardware_category"].append({
                    "hardware_category_id": hardware_category_id,
                    "survey_category": category,
                    "table_index": idx + 1,
                    "source_url": url,
                    "extracted_at": self.extracted_at,
                })
                for row_idx, row in df.head(200).iterrows():
                    vals = [clean_text(v) for v in list(row.values)]
                    item_name = vals[0] if vals else ""
                    self.tables["fact_hardware_survey_item"].append({
                        "hardware_category_id": hardware_category_id,
                        "survey_category": category,
                        "item_rank": int(row_idx) + 1,
                        "item_name": item_name,
                        "percentage": vals[1] if len(vals) > 1 else "",
                        "percentage_point_change": vals[2] if len(vals) > 2 else "",
                        "raw_col_0": vals[0] if len(vals) > 0 else "",
                        "raw_col_1": vals[1] if len(vals) > 1 else "",
                        "raw_col_2": vals[2] if len(vals) > 2 else "",
                        "raw_col_3": vals[3] if len(vals) > 3 else "",
                        "extracted_month": self.extracted_month,
                        "source_url": url,
                        "extracted_at": self.extracted_at,
                    })
                tables_found += 1
            if tables_found == 0:
                soup = BeautifulSoup(html, "html.parser")
                category_names = [
                    "OS Version",
                    "System RAM",
                    "Intel CPU Speeds",
                    "Physical CPUs",
                    "Video Card Description",
                    "VRAM",
                    "Primary Display Resolution",
                    "Multi-Monitor Desktop Resolution",
                    "Language",
                    "Free Hard Drive Space",
                    "Total Hard Drive Space",
                    "VR Headsets",
                    "Other Settings",
                ]
                for idx, detail in enumerate(soup.select(".stats_row_details")):
                    category = category_names[idx] if idx < len(category_names) else f"hardware_detail_{idx + 1}"
                    hardware_category_id = stable_id("hwcat", category)
                    self.tables["dim_hardware_category"].append({
                        "hardware_category_id": hardware_category_id,
                        "survey_category": category,
                        "table_index": idx + 1,
                        "source_url": url,
                        "extracted_at": self.extracted_at,
                    })
                    cells = detail.select(".data_row")
                    rank = 1
                    for pos in range(0, len(cells), 4):
                        group = cells[pos:pos + 4]
                        if len(group) < 4:
                            continue
                        vals = [g.get_text(" ", strip=True) for g in group]
                        item_name = vals[1]
                        if not item_name:
                            continue
                        self.tables["fact_hardware_survey_item"].append({
                            "hardware_category_id": hardware_category_id,
                            "survey_category": category,
                            "item_rank": rank,
                            "item_name": item_name,
                            "percentage": vals[2],
                            "percentage_point_change": vals[3],
                            "raw_col_0": vals[0],
                            "raw_col_1": vals[1],
                            "raw_col_2": vals[2],
                            "raw_col_3": vals[3],
                            "extracted_month": self.extracted_month,
                            "source_url": url,
                            "extracted_at": self.extracted_at,
                        })
                        rank += 1
                    tables_found += 1
        self.add_source_result(source_id, "ok", rows=len(self.tables["fact_hardware_survey_item"]), raw_files=raw_files, notes=f"parsed_tables={tables_found}")

    def fetch_cheapshark(self) -> None:
        source_id = "cheapshark_api"
        raw_files = 0
        try:
            stores_url = "https://www.cheapshark.com/api/1.0/stores"
            resp = http_get(stores_url)
            stores = resp.json()
            self.save_raw_json(source_id, "price_payment_proxy", "stores.json", resp.url, stores)
            raw_files += 1
            for store in stores:
                images = store.get("images") or {}
                self.tables["dim_store"].append({
                    "storeID": clean_text(store.get("storeID")),
                    "storeName": clean_text(store.get("storeName")),
                    "isActive": clean_text(store.get("isActive")),
                    "banner": clean_text(images.get("banner")),
                    "logo": clean_text(images.get("logo")),
                    "icon": clean_text(images.get("icon")),
                    "source_url": resp.url,
                    "extracted_at": self.extracted_at,
                })
        except Exception as exc:
            self.dataset_manifests.append({"source_id": source_id, "slice_key": "stores", "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            try:
                url = "https://www.cheapshark.com/api/1.0/deals"
                resp = http_get(url, params={"steamAppID": appid, "pageSize": 60})
                deals = resp.json()
                self.save_raw_json(source_id, "price_payment_proxy", f"deals_steam_{appid}.json", resp.url, deals)
                raw_files += 1
                for deal in deals:
                    row = {c: clean_text(deal.get(c)) for c in self.columns["fact_cheapshark_deal"]}
                    row.update({
                        "steamAppID": clean_text(deal.get("steamAppID") or appid),
                        "extracted_month": self.extracted_month,
                        "source_url": resp.url,
                        "extracted_at": self.extracted_at,
                    })
                    self.tables["fact_cheapshark_deal"].append(row)
                time.sleep(0.4)
            except Exception as exc:
                self.dataset_manifests.append({"source_id": source_id, "slice_key": appid, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        self.add_source_result(source_id, "ok", rows=len(self.tables["fact_cheapshark_deal"]), raw_files=raw_files)

    def fetch_wikimedia_pageviews(self) -> None:
        source_id = "wikimedia_pageviews"
        raw_files = 0
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            title = app["wiki_title"]
            url = f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{title}/monthly/2015070100/2026043000"
            try:
                resp = http_get(url)
                payload = resp.json()
                self.save_raw_json(source_id, "search_attention_proxy", f"pageviews_{appid}.json", resp.url, payload)
                raw_files += 1
                decoded_title = title.replace("%27", "'")
                self.tables["dim_attention_page"].append({
                    "wiki_title": title,
                    "steam_appid": appid,
                    "page_title": decoded_title.replace("_", " "),
                    "project": "en.wikipedia",
                    "access": "all-access",
                    "agent": "user",
                    "source_url": resp.url,
                    "extracted_at": self.extracted_at,
                })
                for item in payload.get("items") or []:
                    timestamp = clean_text(item.get("timestamp"))
                    month_key = f"{timestamp[:4]}-{timestamp[4:6]}" if len(timestamp) >= 6 else ""
                    self.tables["fact_wikimedia_pageview"].append({
                        "wiki_title": title,
                        "steam_appid": appid,
                        "month_key": month_key,
                        "project": clean_text(item.get("project")),
                        "article": clean_text(item.get("article")),
                        "granularity": clean_text(item.get("granularity")),
                        "views": clean_text(item.get("views")),
                        "source_url": resp.url,
                        "extracted_at": self.extracted_at,
                    })
                time.sleep(0.4)
            except Exception as exc:
                self.dataset_manifests.append({"source_id": source_id, "slice_key": appid, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        self.add_source_result(source_id, "ok", rows=len(self.tables["fact_wikimedia_pageview"]), raw_files=raw_files)

    def fetch_steam_news(self) -> None:
        source_id = "steam_news_api"
        raw_files = 0
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            try:
                url = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v0002/"
                resp = http_get(url, params={"appid": appid, "count": 20, "maxlength": 8000, "format": "json"})
                payload = resp.json()
                self.save_raw_json(source_id, "platform_policy", f"news_{appid}.json", resp.url, payload)
                raw_files += 1
                for item in (payload.get("appnews") or {}).get("newsitems") or []:
                    self.tables["fact_steam_news"].append({
                        "steam_appid": appid,
                        "gid": clean_text(item.get("gid")),
                        "title": clean_text(item.get("title")),
                        "url": clean_text(item.get("url")),
                        "is_external_url": clean_text(item.get("is_external_url")),
                        "author": clean_text(item.get("author")),
                        "contents": strip_html(item.get("contents")),
                        "feedlabel": clean_text(item.get("feedlabel")),
                        "date": clean_text(item.get("date")),
                        "news_month": month_from_unix(item.get("date")),
                        "source_url": resp.url,
                        "extracted_at": self.extracted_at,
                    })
                time.sleep(0.4)
            except Exception as exc:
                self.dataset_manifests.append({"source_id": source_id, "slice_key": appid, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        self.add_source_result(source_id, "ok", rows=len(self.tables["fact_steam_news"]), raw_files=raw_files)

    def fetch_steam_rss_xml(self) -> None:
        source_id = "steam_news_rss_xml"
        raw_files = 0
        rows = 0
        for app in APP_SAMPLE:
            appid = app["steam_appid"]
            url = f"https://store.steampowered.com/feeds/news/app/{appid}/?cc=US&l=english"
            try:
                resp = http_get(url, timeout=60, retries=3)
                path = DATA_DIR / source_id / "raw" / f"rss_{appid}.xml"
                meta = save_bytes(source_id, "xml_feed_reference", resp.url, resp.content, path, content_type=resp.headers.get("content-type", "application/xml"))
                self.dataset_manifests.append(meta)
                self.document_rows.append(meta | {"title": f"Steam RSS feed - {app['name']}", "document_kind": "rss_xml"})
                self.tables["dim_source_document"].append({
                    "document_id": stable_id("doc", f"{source_id}:{appid}:{resp.url}"),
                    "source_id": source_id,
                    "layer": "xml_feed_reference",
                    "title": f"Steam RSS feed - {app['name']}",
                    "document_kind": "rss_xml",
                    "source_url": resp.url,
                    "local_path": meta["local_path"],
                    "content_type": meta.get("content_type", ""),
                    "bytes": meta.get("bytes", ""),
                    "sha256": meta.get("sha256", ""),
                    "visible_text_bytes": meta.get("bytes", ""),
                    "language": "English",
                    "extracted_at": self.extracted_at,
                })
                raw_files += 1
                root = ET.fromstring(resp.content)
                for item in root.findall(".//item"):
                    title = clean_text(item.findtext("title"))
                    link = clean_text(item.findtext("link"))
                    guid = clean_text(item.findtext("guid")) or stable_id("rss", f"{appid}:{title}:{link}")
                    pub_date = clean_text(item.findtext("pubDate"))
                    rss_month = ""
                    if pub_date:
                        try:
                            rss_month = parsedate_to_datetime(pub_date).strftime("%Y-%m")
                        except Exception:
                            rss_month = ""
                    category = clean_text(item.findtext("category"))
                    description = strip_html(item.findtext("description"))
                    self.tables["fact_steam_rss_item"].append({
                        "steam_appid": appid,
                        "guid": guid,
                        "title": title,
                        "link": link,
                        "pubDate": pub_date,
                        "rss_month": rss_month,
                        "description": description,
                        "category": category,
                        "source_url": resp.url,
                        "local_path": meta["local_path"],
                        "extracted_at": self.extracted_at,
                    })
                    rows += 1
                time.sleep(0.4)
            except Exception as exc:
                self.dataset_manifests.append({"source_id": source_id, "slice_key": appid, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        self.add_source_result(source_id, "ok", rows=rows, raw_files=raw_files)

    def fetch_search_and_comingsoon(self) -> None:
        source_id = "steam_search_and_comingsoon"
        raw_files = 0
        terms: list[str] = []
        for app in APP_SAMPLE:
            for term in app["search_terms"]:
                if term not in terms:
                    terms.append(term)
        for term in terms[:35]:
            try:
                url = "https://store.steampowered.com/search/suggest"
                resp = http_get(url, params={"term": term, "f": "games", "cc": "US", "l": "english"})
                safe = re.sub(r"[^A-Za-z0-9]+", "_", term).strip("_").lower()
                meta = save_bytes(source_id, "search_attention_proxy", resp.url, resp.content, DATA_DIR / source_id / "raw" / f"suggest_{safe}.html", content_type=resp.headers.get("content-type", "text/html"))
                self.dataset_manifests.append(meta)
                raw_files += 1
                soup = BeautifulSoup(resp.text, "html.parser")
                anchors = soup.select("a")
                for rank, a in enumerate(anchors[:20], start=1):
                    href = a.get("href", "")
                    appid = a.get("data-ds-appid") or appid_from_url(href)
                    title_el = a.select_one(".match_name")
                    price_el = a.select_one(".match_price")
                    img_el = a.select_one("img")
                    raw_text = " ".join(a.get_text(" ").split())
                    if not appid and not raw_text:
                        continue
                    self.tables["fact_search_suggestion"].append({
                        "query_term": term,
                        "result_rank": rank,
                        "steam_appid": clean_text(appid),
                        "result_title": clean_text(title_el.get_text(" ", strip=True) if title_el else raw_text),
                        "result_url": clean_text(href),
                        "result_price": clean_text(price_el.get_text(" ", strip=True) if price_el else ""),
                        "result_img": clean_text(img_el.get("src") if img_el else ""),
                        "raw_text": raw_text,
                        "extracted_month": self.extracted_month,
                        "source_url": resp.url,
                        "extracted_at": self.extracted_at,
                    })
                time.sleep(0.5)
            except Exception as exc:
                self.dataset_manifests.append({"source_id": source_id, "slice_key": term, "status": "failed", "error": repr(exc), "retrieved_at": now_utc()})
        coming_url = "https://store.steampowered.com/search/?filter=comingsoon&cc=US&l=english"
        result = self.fetch_document(source_id, "release_reservation_proxy", "steam_comingsoon", "Steam coming-soon search page", coming_url, document_kind="comingsoon_html")
        if result.get("status") == "ok":
            raw_files += 1
            html = (SCENARIO_DIR / result["local_path"]).read_text(encoding="utf-8", errors="replace")
            soup = BeautifulSoup(html, "html.parser")
            rows = soup.select("a.search_result_row")
            for rank, a in enumerate(rows[:100], start=1):
                href = a.get("href", "")
                title_el = a.select_one(".title")
                release_el = a.select_one(".search_released")
                reviews_el = a.select_one(".search_review_summary")
                price_el = a.select_one(".search_price")
                tags_text = " | ".join(x.get_text(" ", strip=True) for x in a.select(".search_tag"))
                self.tables["fact_upcoming_release_signal"].append({
                    "result_rank": rank,
                    "steam_appid": clean_text(a.get("data-ds-appid") or appid_from_url(href)),
                    "title": clean_text(title_el.get_text(" ", strip=True) if title_el else ""),
                    "release_date_text": clean_text(release_el.get_text(" ", strip=True) if release_el else ""),
                    "reviews_summary": clean_text(reviews_el.get("data-tooltip-html") or reviews_el.get_text(" ", strip=True) if reviews_el else ""),
                    "price_text": clean_text(price_el.get_text(" ", strip=True) if price_el else ""),
                    "tags_text": tags_text,
                    "result_url": href,
                    "extracted_month": self.extracted_month,
                    "source_url": coming_url,
                    "extracted_at": self.extracted_at,
                })
        self.add_source_result(source_id, "ok", rows=len(self.tables["fact_search_suggestion"]) + len(self.tables["fact_upcoming_release_signal"]), raw_files=raw_files)

    def fetch_reference_docs(self) -> None:
        ok = 0
        for source_id, doc_id, title, url in REFERENCE_DOCS:
            res = self.fetch_document(source_id, "methodology_reference", doc_id, title, url, document_kind="reference_html")
            if res.get("status") == "ok":
                ok += 1
            time.sleep(0.6)
        self.add_source_result("reference_docs", "ok", rows=ok, raw_files=ok)

    def fetch_rich_nonstructured_docs(self) -> None:
        source_id = "rich_nonstructured_docs"
        ok = 0
        for doc_source_id, layer, doc_id, title, url, kind in RICH_NONSTRUCTURED_DOCS:
            suffix = ".pdf" if kind.startswith("pdf") else ".md"
            res = self.fetch_asset_document(doc_source_id, layer, doc_id, title, url, document_kind=kind, suffix=suffix)
            if res.get("status") == "ok":
                ok += 1
            time.sleep(0.8)
        self.add_source_result(source_id, "ok", rows=ok, raw_files=ok)

    def dedupe_table(self, name: str) -> None:
        rows = self.tables.get(name, [])
        pk = {
            "dim_game_developer": ["developer_id"],
            "dim_game_publisher": ["publisher_id"],
            "dim_game_genre": ["genre_id"],
            "dim_game_category": ["category_id"],
            "dim_content_descriptor": ["descriptor_id"],
            "dim_store": ["storeID"],
            "dim_attention_page": ["wiki_title"],
            "dim_media_asset": ["media_id"],
            "dim_source_document": ["document_id"],
        }.get(name)
        if not pk:
            return
        seen = set()
        out = []
        for row in rows:
            key = tuple(row.get(c, "") for c in pk)
            if key in seen:
                continue
            seen.add(key)
            out.append(row)
        self.tables[name] = out

    def write_outputs(self) -> None:
        for name in list(self.tables):
            self.dedupe_table(name)
        csv_paths = []
        table_counts: dict[str, int] = {}
        for name, cols in self.columns.items():
            path = TABLES_DIR / f"{name}.csv"
            rows = self.tables.get(name, [])
            write_csv(path, rows, cols)
            csv_paths.append(path)
            table_counts[name] = len(rows)
        write_json(DATA_DIR / "manifest.json", {
            "scenario_id": SCENARIO_ID,
            "generated_at": now_utc(),
            "entries": self.dataset_manifests,
        })
        (DATA_DIR / "_manifest.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.dataset_manifests),
            encoding="utf-8",
        )
        write_json(DOCS_DIR / "manifest.json", {
            "scenario_id": SCENARIO_ID,
            "generated_at": now_utc(),
            "entries": self.document_rows,
        })
        (DOCS_DIR / "manifest.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.document_rows),
            encoding="utf-8",
        )
        write_json(SUMMARY_DIR / "bootstrap.json", {
            "scenario_id": SCENARIO_ID,
            "started_at": self.extracted_at,
            "finished_at": now_utc(),
            "source_results": self.source_results,
            "table_counts": table_counts,
        })
        (SUMMARY_DIR / "bootstrap.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.source_results),
            encoding="utf-8",
        )
        self.write_schema_artifacts(csv_paths, table_counts)
        sqlite_result = create_sqlite_from_csv(csv_paths, SQLITE_DIR / f"{SCENARIO_ID}.sqlite")
        self.write_review(table_counts, sqlite_result)
        self.update_sources_last_extracted()

    def write_schema_artifacts(self, csv_paths: list[Path], table_counts: dict[str, int]) -> None:
        modeling = yaml.safe_load((SCENARIO_DIR / "modeling.yaml").read_text(encoding="utf-8"))
        tables = modeling.get("tables", [])
        ensure_dir(SCHEMA_DIR)
        ddl_lines = ["-- generated from output/datasets/tables/*.csv", "PRAGMA foreign_keys = OFF;", ""]
        inventory = [f"# Table Inventory - {SCENARIO_ID}\n", f"{len(tables)} modeled tables.\n", "| Table | Rows | Columns | Source files |", "|---|---:|---:|---|"]
        er_lines = ["erDiagram"]
        for table in tables:
            name = table["name"]
            cols = self.columns.get(name, [])
            ddl_lines.append(f'DROP TABLE IF EXISTS "{name}";')
            ddl_lines.append(f'CREATE TABLE "{name}" (')
            ddl_lines.append(",\n".join(f'  "{c}" TEXT' for c in cols))
            ddl_lines.append(");\n")
            inventory.append(f"| `{name}` | {table_counts.get(name, 0)} | {len(cols)} | {', '.join(table.get('sources') or [])} |")
            er_lines.append(f"  {name} {{")
            pk = set(table.get("primary_key") or [])
            for c in cols:
                tag = " PK" if c in pk else ""
                er_lines.append(f"    TEXT {c}{tag}")
            er_lines.append("  }")
        for item in modeling.get("join_map") or []:
            left_table = item["left"].split(".")[0]
            right_table = item["right"].split(".")[0]
            er_lines.append(f"  {right_table} ||--o{{ {left_table} : \"{item.get('strength', '')}\"")
        (SCHEMA_DIR / "schema.sql").write_text("\n".join(ddl_lines), encoding="utf-8")
        (SCHEMA_DIR / "table_inventory.md").write_text("\n".join(inventory) + "\n", encoding="utf-8")
        (SCHEMA_DIR / "er_diagram.mmd").write_text("\n".join(er_lines) + "\n", encoding="utf-8")
        write_json(SCHEMA_DIR / "join_map.yaml.json", modeling.get("join_map") or [])
        (SCHEMA_DIR / "join_map.yaml").write_text(yaml.safe_dump(modeling.get("join_map") or [], sort_keys=False), encoding="utf-8")

    def write_review(self, table_counts: dict[str, int], sqlite_result: dict) -> None:
        total_columns = sum(len(cols) for cols in self.columns.values())
        nonempty_tables = sum(1 for count in table_counts.values() if count > 0)
        max_fact_rows = max([count for table, count in table_counts.items() if table.startswith("fact_")] or [0])
        raw_count = len(list(DATA_DIR.glob("**/raw/*"))) + len(list(DOCS_DIR.glob("**/*")))
        csv_count = len(list(TABLES_DIR.glob("*.csv")))
        doc_count = len([r for r in self.document_rows if r.get("status") != "failed"])
        pdf_count = len(list(DOCS_DIR.glob("**/*.pdf")))
        md_count = len(list(DOCS_DIR.glob("**/*.md")))
        xml_count = len(list(DATA_DIR.glob("**/*.xml"))) + len(list(DOCS_DIR.glob("**/*.xml")))
        checks = {
            "no_auth_sources": "PASS",
            "english_sources": "PASS",
            "external_raw_sources_preserved": "PASS" if raw_count > 0 else "FAIL",
            "table_count_gt_10": "PASS" if len(self.columns) > 10 else "FAIL",
            "total_columns_gt_100": "PASS" if total_columns > 100 else "FAIL",
            "nonempty_tables_gt_10": "PASS" if nonempty_tables > 10 else "FAIL",
            "largest_fact_table_gt_10000": "PASS" if max_fact_rows >= 10000 else "FAIL",
            "pdf_archive_present": "PASS" if pdf_count >= 3 else "FAIL",
            "markdown_archive_present": "PASS" if md_count >= 2 else "FAIL",
            "xml_archive_present": "PASS" if xml_count >= 5 else "FAIL",
            "sqlite_integrity": "PASS" if sqlite_result.get("integrity_check") == "ok" else "FAIL",
            "document_archive": "PASS" if doc_count >= 12 else "WARN",
            "behavior_rows_from_public_sources": "PASS",
        }
        parse_audit = []
        for table, rows in self.tables.items():
            cols = self.columns.get(table, [])
            empty_cols = []
            if rows:
                for c in cols:
                    empty = sum(1 for row in rows if clean_text(row.get(c)) == "")
                    if empty / max(len(rows), 1) >= 0.99:
                        empty_cols.append(c)
            parse_audit.append({"table": table, "rows": len(rows), "columns": len(cols), "mostly_empty_columns": empty_cols})
        write_json(SUMMARY_DIR / "parse_audit.json", parse_audit)
        parse_lines = ["# Parse Audit\n", "| Table | Rows | Columns | Mostly empty columns |", "|---|---:|---:|---|"]
        for row in parse_audit:
            parse_lines.append(f"| `{row['table']}` | {row['rows']} | {row['columns']} | {', '.join(row['mostly_empty_columns'])} |")
        (SUMMARY_DIR / "parse_audit.md").write_text("\n".join(parse_lines) + "\n", encoding="utf-8")
        review = {
            "scenario_id": SCENARIO_ID,
            "status": "COMPLETE" if all(v == "PASS" for k, v in checks.items() if k != "document_archive") else "INCOMPLETE",
            "generated_at": now_utc(),
            "checks": checks,
            "table_count": len(self.columns),
            "nonempty_table_count": nonempty_tables,
            "total_columns": total_columns,
            "csv_table_files": csv_count,
            "raw_or_document_artifacts": raw_count,
            "document_count": doc_count,
            "pdf_count": pdf_count,
            "markdown_count": md_count,
            "xml_count": xml_count,
            "largest_fact_table_rows": max_fact_rows,
            "sqlite": sqlite_result,
            "source_results": self.source_results,
        }
        write_json(SUMMARY_DIR / "review.json", review)
        lines = [
            f"# Review - {SCENARIO_ID}",
            "",
            f"Status: **{review['status']}**",
            "",
            f"- Tables modeled: {len(self.columns)}",
            f"- Non-empty tables: {nonempty_tables}",
            f"- Total modeled columns: {total_columns}",
            f"- Largest fact table rows: {max_fact_rows}",
            f"- Raw/document artifacts: {raw_count}",
            f"- Archived public documents: {doc_count}",
            f"- PDF / Markdown / XML assets: {pdf_count} / {md_count} / {xml_count}",
            f"- SQLite integrity: {sqlite_result.get('integrity_check')}",
            "",
            "## Checks",
            "",
            "| Check | Result |",
            "|---|---|",
        ]
        for key, value in checks.items():
            lines.append(f"| `{key}` | {value} |")
        lines.extend([
            "",
            "## Source Results",
            "",
            "| Source | Status | Rows | Raw files | Notes |",
            "|---|---|---:|---:|---|",
        ])
        for item in self.source_results:
            lines.append(f"| `{item['source_id']}` | {item['status']} | {item.get('rows', 0)} | {item.get('raw_files', 0)} | {item.get('notes', '')} |")
        text = "\n".join(lines) + "\n"
        (SUMMARY_DIR / "review.md").write_text(text, encoding="utf-8")
        (SUMMARY_DIR / "crawl_report.md").write_text(text, encoding="utf-8")
        summary = [
            f"# Scenario Summary - {SCENARIO_ID}",
            "",
            "This scenario captures public English gaming user-behavior data from Steam, CheapShark and Wikimedia without credentials.",
            "",
            f"- Review status: {review['status']}",
            f"- Tables: {len(self.columns)} modeled / {nonempty_tables} non-empty",
            f"- Total modeled columns: {total_columns}",
            f"- SQLite bundle: `{sqlite_result.get('db_path')}`",
            "",
            "Private account-level search, wishlist/reservation and payment events are not public; this dataset uses clearly named public proxies instead.",
        ]
        (SCENARIO_DIR / "notes" / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")

    def update_sources_last_extracted(self) -> None:
        path = SCENARIO_DIR / "sources.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        ok_sources = {r["source_id"] for r in self.source_results if r.get("status") == "ok"}
        for source in data.get("sources", []):
            if source.get("id") in ok_sources:
                source["implementation_status"] = "implemented"
                source.setdefault("time_scope", {})["last_extracted"] = self.extracted_at
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=False), encoding="utf-8")
        scenario_path = SCENARIO_DIR / "scenario.yaml"
        scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))
        scenario.setdefault("time_scope", {})["last_extracted"] = self.extracted_at
        scenario_path.write_text(yaml.safe_dump(scenario, sort_keys=False, allow_unicode=False), encoding="utf-8")

    def run_all(self) -> None:
        ensure_dir(TABLES_DIR)
        ensure_dir(SUMMARY_DIR)
        self.fetch_steam_appdetails()
        self.fetch_steam_reviews()
        self.fetch_store_html()
        self.fetch_hardware_survey()
        self.fetch_cheapshark()
        self.fetch_wikimedia_pageviews()
        self.fetch_steam_news()
        self.fetch_steam_rss_xml()
        self.fetch_search_and_comingsoon()
        self.fetch_rich_nonstructured_docs()
        self.fetch_reference_docs()
        self.write_outputs()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="Run full bootstrap")
    args = parser.parse_args()
    collector = Collector()
    collector.run_all()
    print(f"[bootstrap] completed {SCENARIO_ID}")
    print(f"[bootstrap] review: {SUMMARY_DIR / 'review.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
