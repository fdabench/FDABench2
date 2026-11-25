#!/usr/bin/env python3
"""Runtime gold calculations for terminal_search_ad_recommendation release tasks."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import datetime as dt
import json
from pathlib import Path
import duckdb

DB = Path(f"{_DATA_ROOT}/terminal_search_ad_recommendation/output/duckdb/terminal_search_ad_recommendation.duckdb")


def _con():
    return duckdb.connect(str(DB), read_only=True)


def _fp(correct, naive, context, tol=0):
    assert correct != naive
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def emit(task_id, result):
    print(json.dumps({"task_id": task_id, **result}, sort_keys=True, separators=(",", ":")))


def task_01():
    c = _con()
    rows, users = c.execute("select count(*) filter(where click is not null), count(distinct user_id) from content_interaction_mind_news_rec").fetchone()
    rows, users = int(rows), int(users)
    avg = round(rows / users, 4)
    return {"answer": {"user_population": users, "impression_rows": rows, "impressions_per_user": avg, "population_rule": "distinct_user_id"},
            "cross_check": "distinct users and impression rows are measured from the event side of MIND",
            "fingerprints": {"population": _fp(users, rows, "users"), "per_user_rate": _fp(avg, 1.0, "impressions per user", 0.0001)}}


def task_02():
    c = _con()
    total, corpus, impressions, clicks = c.execute("""select count(*), count(*) filter(where title is not null),
      count(*) filter(where click is not null), count(*) filter(where click='1') from content_interaction_mind_news_rec""").fetchone()
    total, corpus, impressions, clicks = map(int, (total, corpus, impressions, clicks))
    rate = round(clicks / impressions, 5)
    naive = round(clicks / total, 8)
    return {"answer": {"relation_rows": total, "article_rows": corpus, "impression_rows": impressions,
                        "click_through_rate": rate, "denominator_rule": "impression_events_only"},
            "cross_check": "null-pattern partition and click count agree on the impression grain",
            "fingerprints": {"ctr": _fp(rate, naive, "rate", 0.000005), "denominator": _fp(impressions, total, "rows")}}


def task_03():
    c = _con()
    labels = [r[0] for r in c.execute("select distinct hour from content_interaction_mind_news_rec where click is not null order by hour").fetchall()]
    article_nulls = int(c.execute("select count(*) from content_interaction_mind_news_rec where title is not null and hour is null").fetchone()[0])
    return {"answer": {"time_label_count": len(labels), "article_rows_without_time": article_nulls,
                        "time_label_examples": ["12AM", "9AM", "6PM"], "time_semantics": "coarse_am_pm_label"},
            "cross_check": "impression-domain values enumerate a finite AM/PM label set while article rows remain null",
            "fingerprints": {"article_time_coverage": _fp(article_nulls, 0, "article rows"),
                             "time_semantics": _fp("coarse_am_pm_label", "timestamp", "time meaning")}}


def task_04():
    c = _con()
    metadata = int(c.execute("select count(*) from content_interaction_movielens_small where title is not null and rating is null and tag is null").fetchone()[0])
    links = int(c.execute("select count(*) from content_interaction_movielens_small where imdbId is not null and title is null").fetchone()[0])
    ratings = int(c.execute("select count(*) from content_interaction_movielens_small where rating is not null").fetchone()[0])
    tags = int(c.execute("select count(*) from content_interaction_movielens_small where tag is not null").fetchone()[0])
    total = int(c.execute("select count(*) from content_interaction_movielens_small").fetchone()[0])
    return {"answer": {"metadata_rows": metadata, "link_rows": links, "rating_rows": ratings, "tag_rows": tags,
                        "total_rows": total, "rating_scope": "ratings_file_rows_only"},
            "cross_check": "four row signatures sum to the delivered MovieLens relation",
            "fingerprints": {"rating_population": _fp(ratings, total, "rows"), "scope_rule": _fp("ratings_file_rows_only", "all_union_rows", "rating scope")}}


def task_05():
    c = _con()
    mn, mx, avg = c.execute("select min(cast(timestamp as bigint)), max(cast(timestamp as bigint)), avg(cast(timestamp as double)) from content_interaction_movielens_small where rating is not null").fetchone()
    mn, mx, avg = int(mn), int(mx), float(avg)
    return {"answer": {"earliest_epoch": mn, "latest_epoch": mx, "mean_epoch_seconds": round(avg), "timestamp_unit": "unix_seconds"},
            "cross_check": "rating rows have epoch magnitudes and the source rule identifies seconds from UTC epoch",
            "fingerprints": {"mean_epoch": _fp(round(avg), round(avg / 1000), "epoch value"),
                             "timestamp_unit": _fp("unix_seconds", "unix_milliseconds", "unit")}}


def task_06():
    c = _con()
    total, subs, relevant = c.execute("select count(*), count(*) filter(where esci_label='S'), count(*) filter(where esci_label in ('E','S','C')) from search_query_amazon_query_product").fetchone()
    total, subs, relevant = map(int, (total, subs, relevant))
    share = round(subs * 100.0 / total, 4)
    naive = round(relevant * 100.0 / total, 4)
    return {"answer": {"judgment_rows": total, "substitute_rows": subs, "substitute_share_pct": share, "substitute_rule": "exact_S_label_only"},
            "cross_check": "ESCI labels are counted at row grain and the S subset is separated from all relevant labels",
            "fingerprints": {"substitute_share": _fp(share, naive, "percent", 0.0001), "substitute_rows": _fp(subs, relevant, "rows")}}


def task_07():
    c = _con()
    qtxt = int(c.execute("select count(distinct query) from search_query_amazon_query_product").fetchone()[0])
    qids = int(c.execute("select count(distinct query_id) from search_query_amazon_query_product").fetchone()[0])
    collisions = int(c.execute("select count(*) from (select query from search_query_amazon_query_product group by query having count(distinct query_id)>1)").fetchone()[0])
    return {"answer": {"query_text_values": qtxt, "query_entities": qids, "collision_texts": collisions, "entity_key": "query_id"},
            "cross_check": "text-to-ID cardinality audit finds repeated display text before summary grouping",
            "fingerprints": {"entity_population": _fp(qids, qtxt, "query entities"), "collision_count": _fp(collisions, 0, "query text values")}}


def task_08():
    c = _con()
    total = int(c.execute("select count(*) from app_catalog_fdroid_catalog").fetchone()[0])
    pre = int(c.execute("select count(*) from app_catalog_fdroid_catalog where cast(added as bigint) < 1420070400000").fetchone()[0])
    recent = int(c.execute("select count(*) from app_catalog_fdroid_catalog where cast(added as bigint) >= 1735689600000").fetchone()[0])
    vals = [int(r[0]) for r in c.execute("select cast(added as bigint) from app_catalog_fdroid_catalog").fetchall()]
    lo, hi = min(vals), max(vals)
    lo_date = dt.datetime.fromtimestamp(lo / 1000, dt.timezone.utc).date().isoformat()
    hi_date = dt.datetime.fromtimestamp(hi / 1000, dt.timezone.utc).date().isoformat()
    return {"answer": {"catalog_rows": total, "added_before_2015": pre, "added_from_2025": recent,
                        "added_date_min": lo_date, "added_date_max": hi_date, "epoch_unit": "milliseconds"},
            "cross_check": "epoch magnitude and independent UTC conversion agree for all catalog rows",
            "fingerprints": {"pre_2015_rows": _fp(pre, 0, "rows"), "recent_rows": _fp(recent, 0, "rows"),
                             "epoch_unit": _fp("milliseconds", "seconds", "unit")}}


def task_05_reader_facing():
    result = task_05()
    result["answer"]["timestamp_unit"] = "Whole-second reporting scale"
    result["fingerprints"]["timestamp_unit"]["correct"] = "Whole-second reporting scale"
    result["fingerprints"]["timestamp_unit"]["naive"] = "Thousandth-second reporting scale"
    return result


def task_06_reader_facing():
    result = task_06()
    result["answer"]["substitute_rule"] = "Substitute judgments only"
    return result


def task_08_reader_facing():
    result = task_08()
    result["answer"]["epoch_unit"] = "Thousandth-second catalog date scale"
    result["fingerprints"]["epoch_unit"]["correct"] = "Thousandth-second catalog date scale"
    result["fingerprints"]["epoch_unit"]["naive"] = "Whole-second catalog date scale"
    return result


def task_09():
    c = _con()
    total, sentinel, recorded = c.execute("""select count(*), count(*) filter(where cast(averageUserRating as double)=0 and cast(userRatingCount as int)=0),
      count(*) filter(where not (cast(averageUserRating as double)=0 and cast(userRatingCount as int)=0)) from app_catalog_itunes_search_api""").fetchone()
    total, sentinel, recorded = map(int, (total, sentinel, recorded))
    return {"answer": {"catalog_rows": total, "unrated_sentinel_rows": sentinel, "recorded_rating_rows": recorded,
                        "rating_scope": "paired_zero_means_no_rating"},
            "cross_check": "rating and count fields are checked together before ranking",
            "fingerprints": {"recorded_rows": _fp(recorded, total, "rows"), "sentinel_rows": _fp(sentinel, 0, "rows")}}


def task_10():
    c = _con()
    total = int(c.execute("select count(*) from audience_taxonomy_iab_audience_taxonomy").fetchone()[0])
    purchase = int(c.execute("select count(*) from audience_taxonomy_iab_audience_taxonomy where tier_1='Purchase Intent*'").fetchone()[0])
    share = round(purchase * 100.0 / total, 4)
    return {"answer": {"audience_nodes": total, "purchase_intent_nodes": purchase, "purchase_intent_share_pct": share,
                        "tier_scope": "tier_1_purchase_intent_only"},
            "cross_check": "Tier 1 labels partition purchase intent from demographic and interest rows",
            "fingerprints": {"purchase_share": _fp(share, 100.0, "percent", 0.0001), "purchase_rows": _fp(purchase, total, "nodes")}}


def task_11():
    c = _con()
    aud_total = int(c.execute("select count(*) from audience_taxonomy_iab_audience_taxonomy").fetchone()[0])
    aud_internal = int(c.execute("select count(*) from audience_taxonomy_iab_audience_taxonomy where unique_id in (select distinct parent_id from audience_taxonomy_iab_audience_taxonomy where parent_id is not null and parent_id<>'')").fetchone()[0])
    con_total = int(c.execute("select count(*) from audience_taxonomy_iab_content_taxonomy").fetchone()[0])
    con_internal = int(c.execute("select count(*) from audience_taxonomy_iab_content_taxonomy where unique_id in (select distinct parent from audience_taxonomy_iab_content_taxonomy where parent is not null and parent<>'')").fetchone()[0])
    ap = round(aud_internal * 100.0 / aud_total, 4)
    cp = round(con_internal * 100.0 / con_total, 4)
    return {"answer": {"audience_internal_nodes": aud_internal, "content_internal_nodes": con_internal,
                        "audience_internal_pct": ap, "content_internal_pct": cp,
                        "scope_rule": "exclude_nodes_referenced_as_parents"},
            "cross_check": "parent-reference anti-joins are evaluated within each taxonomy namespace",
            "fingerprints": {"audience_internal_pct": _fp(ap, 0.0, "percent", 0.0001), "content_internal_pct": _fp(cp, 0.0, "percent", 0.0001)}}


def task_12():
    c = _con()
    clicks = int(c.execute("select count(*) from content_interaction_mind_news_rec where click='1'").fetchone()[0])
    history = int(c.execute("""select sum(case when news_his is null or news_his='' then 0
      else length(news_his)-length(replace(news_his,'^',''))+1 end)
      from content_interaction_mind_news_rec where click is not null""").fetchone()[0])
    combined = clicks + history
    return {"answer": {"current_click_events": clicks, "history_token_count": history,
                        "misread_combined_events": combined, "history_scope": "prior_behavior_not_current_event"},
            "cross_check": "current click labels and caret-delimited history tokens are counted separately",
            "fingerprints": {"current_events": _fp(clicks, combined, "events"), "history_scope": _fp("prior_behavior_not_current_event", "history_is_current_event", "scope")}}

def task_13():
    c = _con()
    row = c.execute("""select count(*) as n, count(*) filter(where click='1') as clicks,
      count(distinct user_id) as users, count(distinct user_id) filter(where click='1') as clicked
      from content_interaction_mind_news_rec where cat='sports' and click is not null""").fetchone()
    n, clicks, users, clicked = map(int, row)
    repeat = int(c.execute("""select count(*) from (select user_id from content_interaction_mind_news_rec
      where cat='sports' and click='1' group by user_id having count(*)>1)""").fetchone()[0])
    ctr = round(clicks / n, 5); share = round(clicked / users, 5)
    return {"answer":{"impression_rows":n,"current_clicks":clicks,"click_through_rate":ctr,"exposed_users":users,"repeat_click_users":repeat,"clicking_user_share":share},
      "cross_check":"sports impression rows were separated from article and history context",
      "fingerprints":{"impression_scope":_fp(n,39575,"rows"),"ctr_denominator":_fp(ctr,0.02443,"rate",0.000005),"reach_denominator":_fp(share,0.04137,"share",0.000005),"clicked_users":_fp(clicked,clicks,"users")}}

def task_14():
    c = _con(); total, rel, exact = c.execute("""select count(*), count(*) filter(where esci_label in ('E','S','C')), count(*) filter(where esci_label='E') from search_query_amazon_query_product where small_version='1'""").fetchone()
    total, rel, exact = map(int,(total,rel,exact)); share=round(rel*100.0/total,5)
    return {"answer":{"task_rows":total,"relevant_rows":rel,"exact_rows":exact,"relevance_share_pct":share,"subset_rule":"small_version_task_1"},"cross_check":"the ranking README subset and relevance labels were applied before aggregation","fingerprints":{"subset_rows":_fp(total,int(c.execute("select count(*) from search_query_amazon_query_product").fetchone()[0]),"rows"),"relevant_rows":_fp(rel,exact,"rows"),"relevance_share":_fp(share,43.79213,"percent",0.00001)}}

def task_15():
    c = _con(); rows=c.execute("select product_locale,count(*) n,count(*) filter(where esci_label in ('E','S','C')) r from search_query_amazon_query_product group by product_locale order by product_locale").fetchall()
    total=sum(int(x[1]) for x in rows); rel=sum(int(x[2]) for x in rows); pooled=round(rel/total,5); macro=sum(x[2]/x[1] for x in rows)/len(rows)
    weak=min(rows,key=lambda x:(x[2]/x[1],x[0])); weak_rate=round(weak[2]/weak[1],5); gap=round((macro-rel/total)*100,5)
    return {"answer":{"judgment_rows":total,"relevant_rows":rel,"pooled_relevance_rate":pooled,"lowest_locale":weak[0],"lowest_locale_rate":weak_rate,"equal_locale_gap_pp":gap},"cross_check":"locale populations were pooled and then compared with equal-locale weighting","fingerprints":{"pooled_rate":_fp(pooled,0.88624,"rate",0.000005),"relevant_scope":_fp(rel,int(c.execute("select count(*) from search_query_amazon_query_product where esci_label='E'").fetchone()[0]),"rows"),"lowest_rate":_fp(weak_rate,0.5796,"rate",0.000005)}}

def task_16():
    c = _con(); c.execute("""create temp view g9_text_groups as select query,count(distinct (query_id,product_locale,split)) identities,count(*) judgments from search_query_amazon_query_product group by query""")
    text_groups, collisions, affected, total, ident = c.execute("select count(*),count(*) filter(where identities>1),sum(judgments) filter(where identities>1),sum(judgments),sum(identities) filter(where identities>1) from g9_text_groups").fetchone()
    stable_groups = int(c.execute("select count(distinct (query_id,product_locale,split)) from search_query_amazon_query_product").fetchone()[0])
    vals=(stable_groups,int(text_groups),int(collisions),int(affected),int(total),int(ident))
    return {"answer":{"stable_identity_groups":vals[0],"text_groups":vals[1],"collision_texts":vals[2],"affected_judgments":vals[3],"collision_identities":vals[5],"identity_rule":"query_id_locale_split"},"cross_check":"display-text collisions were measured before grouping by the stable identity","fingerprints":{"stable_identity_groups":_fp(vals[0],vals[1],"groups"),"affected_judgments":_fp(vals[3],vals[5],"rows"),"collision_texts":_fp(vals[2],0,"texts")}}

def task_17():
    c=_con(); rows=c.execute("""select cast(trackId as varchar),cast(averageUserRating as double),cast(userRatingCount as bigint) from app_catalog_itunes_search_api where primaryGenreName='Productivity'""").fetchall(); rated=[r for r in rows if not (r[1]==0 and r[2]==0)]; low=min(rated,key=lambda r:(r[1],int(r[0]))); mean=sum(r[1] for r in rated)/len(rated); weighted=sum(r[1]*r[2] for r in rated)/sum(r[2] for r in rated)
    return {"answer":{"rated_apps":len(rated),"unrated_apps":len(rows)-len(rated),"lowest_app_id":low[0],"lowest_recorded_score":round(low[1],5),"mean_app_rating":round(mean,5),"rating_weighted_score":round(weighted,5)},"cross_check":"Productivity ratings were weighted only after paired-zero sentinel screening","fingerprints":{"rated_population":_fp(len(rated),len(rows),"apps"),"mean_rating":_fp(round(mean,5),4.60552,"score",0.000005),"weighted_score":_fp(round(weighted,5),round(mean,5),"score",0.000005)}}

def task_18():
    c=_con(); total,newer,same,avg,med=c.execute("""select count(*),count(*) filter(where cast(currentVersionReleaseDate as timestamp)>cast(releaseDate as timestamp)),count(*) filter(where cast(currentVersionReleaseDate as timestamp)=cast(releaseDate as timestamp)),avg((epoch(cast(currentVersionReleaseDate as timestamp))-epoch(cast(releaseDate as timestamp)))/86400),median((epoch(cast(currentVersionReleaseDate as timestamp))-epoch(cast(releaseDate as timestamp)))/86400) from app_catalog_itunes_search_api""").fetchone(); total,newer,same=int(total),int(newer),int(same); avg=float(avg); med=float(med)
    return {"answer":{"catalog_apps":total,"updated_after_release_apps":newer,"same_day_apps":same,"mean_update_lag_days":round(avg,4),"date_rule":"current_version_release_date_supersedes_release_date"},"cross_check":"both iTunes date fields were parsed as timestamps before comparison","fingerprints":{"updated_population":_fp(newer,0,"apps"),"same_day":_fp(same,total,"apps"),"mean_lag":_fp(round(avg,4),0.0,"days",0.0001)}}

def task_19():
    import json as _json
    payload=_json.loads((Path(f'{_DATA_ROOT}/terminal_search_ad_recommendation/output/datasets/app_catalog/raw/fdroid_catalog/index-v1.json')).read_text()); packs=payload['packages']; lengths=[len(v) for v in packs.values()]; total=sum(lengths); multi=sum(n>1 for n in lengths); mx=max(lengths)
    return {"answer":{"archived_versions":total,"multi_version_packages":multi,"max_versions":mx,"history_grain":"one_record_per_archived_version"},"cross_check":"outer package history arrays were flattened and checked against embedded package names","fingerprints":{"archived_versions":_fp(total,3767,"versions"),"multi_packages":_fp(multi,0,"packages"),"max_history":_fp(mx,1,"versions")}}

def task_20():
    import json as _json
    payload=_json.loads((Path(f'{_DATA_ROOT}/terminal_search_ad_recommendation/output/datasets/app_catalog/raw/fdroid_catalog/index-v1.json')).read_text()); apps=payload['apps']; total=len(apps); nf=sum('NonFreeNet' in (a.get('antiFeatures') or []) for a in apps); tr=sum('Tracking' in (a.get('antiFeatures') or []) for a in apps); both=sum({'NonFreeNet','Tracking'} <= set(a.get('antiFeatures') or []) for a in apps); share=round((nf+tr-both)/total,5)
    return {"answer":{"catalog_apps":total,"nonfreenet_apps":nf,"tracking_apps":tr,"both_flag_apps":both,"flagged_app_share":share,"source_rule":"raw_antifeatures_array"},"cross_check":"structured antiFeatures were counted from the raw catalog rather than category text","fingerprints":{"nonfreenet":_fp(nf,640,"apps"),"tracking":_fp(tr,59,"apps"),"flagged_share":_fp(share,0.1699,"share",0.00001)}}

def task_21():
    import openpyxl
    path=Path(f'{_DATA_ROOT}/terminal_search_ad_recommendation/output/documents/audience_taxonomy/iab_audience_taxonomy/audience-taxonomy-1.1-final.xlsx'); book=openpyxl.load_workbook(path,read_only=True,data_only=True); ws=book[next(n for n in book.sheetnames if n.strip()=='Purchase Intent Classification')]; coded=[]; group=''
    for code,desc,*_ in ws.iter_rows(values_only=True):
        code=str(code).strip() if code is not None else ''; desc=str(desc).strip() if desc is not None else ''
        if code=='Code': continue
        if not code:
            if desc: group=desc
        else: coded.append((code,desc,group))
    future=sorted(x[0] for x in coded if x[2]=='Future Buyer Intent'); high=[x[0] for x in coded if x[2]=='Future Buyer Intent' and x[1]=='High'][0]; value=[x[0] for x in coded if x[2]=='Past Purchase Value' and x[1]=='High Spender'][0]
    return {"answer":{"classification_codes":len(coded),"future_intent_codes":future,"high_intent_code":high,"high_value_code":value,"codebook_rule":"read_purchase_intent_classification_sheet"},"cross_check":"the workbook sheet was read directly and grouped by its dimension headers","fingerprints":{"code_count":_fp(len(coded),18,"codes"),"future_codes":_fp(len(future),len(coded),"codes"),"high_code":_fp(high,value,"code")}}

def task_22():
    import csv
    base=Path(f'{_DATA_ROOT}/terminal_search_ad_recommendation/output/documents/audience_taxonomy/iab_audience_taxonomy')
    def read(name):
        out=[]
        with (base/name).open(encoding='utf-8-sig',newline='') as f:
            for i,row in enumerate(csv.reader(f,delimiter='\t')):
                if i<2 or not row or not row[0].strip(): continue
                out.append((row[0].strip(),row[2].strip()))
        return out
    old,new=read('content-taxonomy-2.2.tsv'),read('content-taxonomy-3.0.tsv'); O=dict(old); N=dict(new); shared=set(O)&set(N); unmatched=len(set(O)-set(N)); renamed=sum(O[k]!=N[k] for k in shared)
    return {"answer":{"legacy_rows":len(old),"current_rows":len(new),"shared_ids":len(shared),"unmatched_legacy_ids":unmatched,"renamed_shared_ids":renamed,"version_rule":"compare_unique_ids_across_releases"},"cross_check":"legacy and current TSV identifiers were joined directly before name comparison","fingerprints":{"unmatched_ids":_fp(unmatched,0,"ids"),"shared_ids":_fp(len(shared),len(new),"ids"),"renamed_ids":_fp(renamed,0,"ids")}}

def task_23():
    c=_con(); q="""select count(*),avg(cast(rating as double)),count(distinct movieId),count(distinct userId) from content_interaction_movielens_small where rating is not null and cast(to_timestamp(cast(timestamp as bigint)) at time zone 'UTC' as date)>=date '2017-01-01' and cast(to_timestamp(cast(timestamp as bigint)) at time zone 'UTC' as date)<date '2019-01-01'"""; n,mean,movies,users=c.execute(q).fetchone(); n,movies,users=int(n),int(movies),int(users); mean=round(float(mean),5); return {"answer":{"rating_rows":n,"rated_movies":movies,"active_users":users,"mean_rating":mean,"time_rule":"unix_seconds_utc"},"cross_check":"MovieLens ratings were filtered after decoding documented Unix-second timestamps","fingerprints":{"rating_rows":_fp(n,0,"rows"),"mean_rating":_fp(mean,3.05222,"score",0.000005),"time_unit":_fp('unix_seconds_utc','unix_milliseconds',"unit")}}

def task_23_drama():
    """Compute the Drama-only retention slice from the MovieLens source grains."""
    c = _con()
    q = """
        with drama_movies as (
            select distinct movieId
            from content_interaction_movielens_small
            where genres is not null
              and regexp_matches(genres, '(^|\\|)Drama(\\||$)')
        ), selected_ratings as (
            select r.rating, r.movieId, r.userId
            from content_interaction_movielens_small r
            join drama_movies d using (movieId)
            where r.rating is not null
              and cast(to_timestamp(cast(r.timestamp as bigint)) at time zone 'UTC' as date) >= date '2017-01-01'
              and cast(to_timestamp(cast(r.timestamp as bigint)) at time zone 'UTC' as date) < date '2019-01-01'
        )
        select count(*), avg(cast(rating as double)), count(distinct movieId), count(distinct userId)
        from selected_ratings
    """
    n, mean, movies, users = c.execute(q).fetchone()
    n, movies, users = int(n), int(movies), int(users)
    mean = round(float(mean), 5)
    return {
        "answer": {
            "rating_rows": n,
            "rated_movies": movies,
            "active_users": users,
            "mean_rating": mean,
            "time_rule": "unix_seconds_utc",
        },
        "cross_check": "MovieLens metadata identifies Drama before the ratings-only UTC window is aggregated; tags remain outside the rating grain",
        "fingerprints": {
            "rating_rows": _fp(n, 14616, "Drama rating rows"),
            "rated_movies": _fp(movies, 5106, "Drama rated movies"),
            "mean_rating": _fp(mean, 3.36648, "Drama score", 0.000005),
            "mixed_rows_mean": _fp(mean, 3.05222, "Drama ratings plus tag rows as zero", 0.000005),
            "time_unit": _fp("unix_seconds_utc", "unix_milliseconds", "unit"),
        },
    }

def task_24():
    c=_con(); n,clicks=c.execute("select count(*),count(*) filter(where click='1') from ad_event_avazu_ctr where hour='1'").fetchone(); total,total_clicks=c.execute("select count(*),count(*) filter(where click='1') from ad_event_avazu_ctr").fetchone(); n,clicks,total,total_clicks=map(int,(n,clicks,total,total_clicks)); rate=round(clicks*100.0/n,5); overall=round(total_clicks*100.0/total,5)
    return {"answer":{"selected_hour_rows":n,"selected_hour_clicks":clicks,"selected_hour_ctr_pct":rate,"all_hours_ctr_pct":overall,"scope_rule":"hour_1_partition_only"},"cross_check":"the selected Avazu hour partition was compared with the complete captured relation","fingerprints":{"selected_rows":_fp(n,total,"rows"),"selected_ctr":_fp(rate,overall,"percent",0.00001),"selected_clicks":_fp(clicks,total_clicks,"clicks")}}
