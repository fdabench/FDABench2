"""Runtime references for the ten batch static rebuilds; existing cores are untouched."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import datetime as dt
import glob
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from zoneinfo import ZoneInfo

import duckdb
import openpyxl

BASE = Path(__file__).resolve().parents[3]
SCENARIO = "terminal_search_ad_recommendation"
ROOT = Path(f"{_DATA_ROOT}") / SCENARIO
from sources import src


def source(rel):
    return Path(src(rel, scenario=SCENARIO))


def connect():
    os.chdir(ROOT)
    con = duckdb.connect(str(ROOT / "output/duckdb" / (SCENARIO + ".duckdb")), read_only=True)
    con.execute("SET threads=1")
    con.execute("SET TimeZone='UTC'")
    return con


def fp(correct, naive, context, tol=0):
    if naive is not None:
        assert abs(correct - naive) > tol, context
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def esci_subset(con):
    text = source("documents/search_query/amazon_query_product/esci_github_readme.md").read_text()
    flag = re.search(r'df_task_1 = .*?\["(\w+)"\] == (\d+)', text)
    assert flag, "Task 1 selection must be recoverable from the release README"
    field, enabled = flag.groups()
    assert field in {r[0] for r in con.execute("DESCRIBE search_query_amazon_query_product").fetchall()}
    return field, enabled


def evaluation(con):
    field, enabled = esci_subset(con)
    con.execute(f'CREATE TEMP VIEW ranking AS SELECT * FROM search_query_amazon_query_product WHERE "{field}" = \'{enabled}\'')
    def summary(table):
        return con.execute(f"""SELECT count(*) FILTER(WHERE split='train'),
          count(*) FILTER(WHERE split='test'),
          count(DISTINCT query_id) FILTER(WHERE split='test') FROM {table}""").fetchone()
    train, test, entities = summary("ranking")
    full_train, full_test, full_entities = summary("search_query_amazon_query_product")
    texts = con.execute("SELECT count(DISTINCT query) FROM ranking WHERE split='test'").fetchone()[0]
    excluded = full_train + full_test - train - test
    test_text_entities = con.execute("SELECT count(DISTINCT query) FROM ranking WHERE split='test'").fetchone()[0]
    test_text_collision_rows = con.execute("""SELECT count(*) FROM ranking
      WHERE split='test' AND query IN (
        SELECT query FROM ranking WHERE split='test' GROUP BY query
        HAVING count(DISTINCT query_id) > 1)""").fetchone()[0]
    answer = dict(train_judgments=train, test_judgments=test, test_query_entities=entities,
                  test_text_entities=test_text_entities,
                  test_text_collision_rows=test_text_collision_rows,
                  test_mean_depth=round(test / entities, 5), excluded_judgments=excluded)
    partitions = con.execute("SELECT product_locale, split, count(*) FROM ranking GROUP BY ALL").fetchall()
    assert sum(n for _, split, n in partitions if split == 'test') == test
    assert sum(n for _, split, n in partitions if split == 'train') == train
    return answer, {
        "test_population": fp(test, full_test, "test judgments"),
        "train_population": fp(train, full_train, "training judgments"),
        "test_entities": fp(entities, full_entities, "test query identities"),
        "text_depth": fp(answer['test_mean_depth'], round(test / texts, 5), "mean test depth", 0.000005),
        "excluded_population": fp(excluded, None, "judgments outside ranking")}, {}


def recency(con, artifact=None):
    con.execute("""CREATE TEMP TABLE recency AS SELECT packageName AS app_key,
        CAST(to_timestamp(CAST(added AS BIGINT)/1000) AT TIME ZONE 'UTC' AS DATE) AS added_date,
        CAST(to_timestamp(CAST(lastUpdated AS BIGINT)/1000) AT TIME ZONE 'UTC' AS DATE) AS last_updated_date,
        added AS added_raw, lastUpdated AS last_updated_raw
        FROM app_catalog_fdroid_catalog
        WHERE CAST(to_timestamp(CAST(added AS BIGINT)/1000) AT TIME ZONE 'UTC' AS DATE) < DATE '2020-01-01'""")
    rows = con.execute("SELECT * FROM recency ORDER BY app_key").fetchall()
    n, lo, hi, active, lag = con.execute("""SELECT count(*), min(added_date), max(added_date),
        count(*) FILTER(WHERE last_updated_date >= DATE '2025-01-01'),
        median(last_updated_date-added_date) FROM recency""").fetchone()
    original = con.execute("SELECT packageName, added, lastUpdated FROM app_catalog_fdroid_catalog ORDER BY packageName").fetchall()
    decoded = [(p, dt.datetime.fromtimestamp(int(a)/1000, dt.timezone.utc).date(),
                dt.datetime.fromtimestamp(int(u)/1000, dt.timezone.utc).date(), a, u) for p, a, u in original]
    independent = [r for r in decoded if r[1] < dt.date(2020, 1, 1)]
    assert rows == independent and len({r[0] for r in rows}) == n
    naive_seconds = con.execute("""SELECT count(*) FROM app_catalog_fdroid_catalog
      WHERE to_timestamp(CAST(added AS BIGINT)) < TIMESTAMPTZ '2020-01-01 00:00:00+00'""").fetchone()[0]
    naive_cohort = sum(r[2] < dt.date(2020, 1, 1) for r in decoded)
    digest = hashlib.sha256()
    for row in rows:
        digest.update(('\x1f'.join(str(v) for v in row) + '\n').encode())
    if artifact:
        path = str(Path(artifact).resolve()).replace("'", "''")
        con.execute(f"COPY (SELECT * FROM recency ORDER BY app_key) TO '{path}' (FORMAT PARQUET)")
    answer = dict(artifact_rows=n, date_min=lo.isoformat(), date_max=hi.isoformat(),
                  updated_since_2025=active, median_maintenance_days=float(lag))
    return answer, {
        "cohort_rows": fp(n, naive_cohort, "introduced versus last-updated cohort"),
        "seconds_cohort": fp(n, naive_seconds, "cohort with seconds decoding"),
        "active_legacy_apps": fp(active, None, "legacy apps maintained since 2025"),
        "maintenance_span": fp(float(lag), None, "median calendar days")}, {"canonical_sha256": digest.hexdigest()}


def summary_repair(con):
    con.execute("""CREATE TEMP VIEW text_groups AS SELECT query,
        count(DISTINCT (query_id,product_locale,split)) AS identities, count(*) AS judgments
        FROM search_query_amazon_query_product GROUP BY ALL""")
    groups = con.execute("SELECT count(*) FROM (SELECT DISTINCT query_id,product_locale,split FROM search_query_amazon_query_product)").fetchone()[0]
    text_groups, collisions, affected, rows = con.execute("""SELECT count(*),
        count(*) FILTER(WHERE identities>1), sum(judgments) FILTER(WHERE identities>1), sum(judgments)
        FROM text_groups""").fetchone()
    path = Path(__file__).parent / (SCENARIO + '.14')
    spec = importlib.util.spec_from_file_location('a9f_summary_reference', path/'reference/gold_query_summary.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cases = json.loads((path/'reference/suite.json').read_text())['cases']
    for case in cases:
        assert mod.summarize(case['call']['rows']) == case['expected']
    collision_entities = con.execute("SELECT sum(identities) FROM text_groups WHERE identities>1").fetchone()[0]
    dedup_rows = con.execute("SELECT count(*) FROM (SELECT DISTINCT query_id,query,product_locale,split FROM search_query_amazon_query_product)").fetchone()[0]
    answer = dict(query_groups=groups, collision_groups=collisions,
                  collision_identity_count=collision_entities,
                  affected_judgments=affected, judgment_rows=rows)
    assert groups - text_groups == collision_entities - collisions
    return answer, {
        "production_groups": fp(groups, text_groups, "identity-key versus display-key groups"),
        "collision_groups": fp(collisions, None, "display texts spanning summary keys"),
        "affected_judgments": fp(affected, collision_entities, "judgments versus identities in collisions"),
        "judgment_conservation": fp(rows, dedup_rows, "judgments versus deduplicated projections")}, {}


def sports_reach(con):
    rows = con.execute("SELECT click,user_id,news_his FROM content_interaction_mind_news_rec WHERE cat='sports'").fetchall()
    impressions = [r for r in rows if r[0] is not None]
    clicks = sum(r[0] == '1' for r in impressions)
    users = {r[1] for r in impressions}
    clicked = {r[1] for r in impressions if r[0] == '1'}
    history = sum(len([n for n in (r[2] or '').split('^') if n]) for r in impressions)
    requests = con.execute("SELECT count(DISTINCT imp_id) FROM content_interaction_mind_news_rec WHERE cat='sports' AND click IS NOT NULL").fetchone()[0]
    assert (len(impressions), clicks, len(users), len(clicked)) == con.execute("""SELECT count(click),
      count(*) FILTER(WHERE click='1'),count(DISTINCT user_id) FILTER(WHERE click IS NOT NULL),
      count(DISTINCT user_id) FILTER(WHERE click='1') FROM content_interaction_mind_news_rec WHERE cat='sports'""").fetchone()
    repeat_click_users = len([u for u in clicked if sum(r[1] == u and r[0] == '1' for r in impressions) > 1])
    answer = dict(impression_rows=len(impressions), current_clicks=clicks, click_through_rate=round(clicks/len(impressions),5),
                  exposed_users=len(users), clicked_users=len(clicked), repeat_click_users=repeat_click_users,
                  clicking_user_share=round(len(clicked)/len(users),5))
    return answer, {
        "impression_scope": fp(len(impressions), len(rows), "sports impression versus union rows"),
        "request_grain": fp(len(impressions), requests, "sports candidates versus impression request IDs"),
        "ctr_denominator": fp(answer['click_through_rate'], round(clicks/len(rows),5), "sports CTR", 0.000005),
        "history_contamination": fp(clicks, clicks+history, "current versus historical clicks"),
        "reach_denominator": fp(answer['clicking_user_share'], round(len(clicked)/len(impressions),5), "user reach", 0.000005),
        "exposed_users": fp(len(users), None, "sports audience"),
        "clicked_users": fp(len(clicked), clicks, "people versus click events")}, {}


def relevance(con):
    text = source("documents/search_query/amazon_query_product/esci_github_readme.md").read_text()
    assert 'Exact, Substitute, Complement, Irrelevant' in text
    locale = con.execute("""SELECT product_locale,count(*),count(*) FILTER(WHERE esci_label IN ('E','S','C')),
        count(*) FILTER(WHERE esci_label='E') FROM search_query_amazon_query_product GROUP BY product_locale ORDER BY product_locale""").fetchall()
    n, relevant, exact = (sum(r[i] for r in locale) for i in (1,2,3))
    weakest = min(locale, key=lambda r: (r[2]/r[1], r[0]))
    macro = sum(r[2]/r[1] for r in locale)/len(locale)
    labels = dict(con.execute("SELECT esci_label,count(*) FROM search_query_amazon_query_product GROUP BY esci_label").fetchall())
    assert relevant == sum(labels[k] for k in ('E','S','C'))
    assert n == sum(labels.values())
    text_macro = con.execute("""SELECT avg(rel/n) FROM (SELECT query,count(*) AS n,
        count(*) FILTER(WHERE esci_label IN ('E','S','C'))::DOUBLE AS rel
        FROM search_query_amazon_query_product GROUP BY query)""").fetchone()[0]
    answer = dict(judgment_rows=n, relevant_rows=relevant, overall_relevance_rate=round(relevant/n,5),
                  lowest_locale=weakest[0], lowest_locale_rate=round(weakest[2]/weakest[1],5),
                  locale_macro_gap_pp=round((macro-relevant/n)*100,5))
    return answer, {
        "judgment_rows": fp(n,None,"delivered judgments"),
        "relevant_labels": fp(relevant,exact,"relevant versus exact judgments"),
        "strict_relevance": fp(answer['overall_relevance_rate'],round(exact/n,5),"pooled relevance",0.000005),
        "equal_locale_weight": fp(answer['overall_relevance_rate'],round(macro,5),"equal-locale average",0.000005),
        "text_macro": fp(answer['overall_relevance_rate'],round(text_macro,5),"text-level average",0.000005),
        "weakest_rate": fp(answer['lowest_locale_rate'],round(weakest[3]/weakest[1],5),"weakest-store relevance",0.000005)}, {}


def ratings_portfolio(con):
    rows = con.execute("""SELECT trackId,averageUserRating,userRatingCount FROM app_catalog_itunes_search_api
        WHERE primaryGenreName='Productivity' ORDER BY trackId""").fetchall()
    numeric = [(key,Decimal(score),int(count)) for key,score,count in rows]
    rated = [r for r in numeric if not (r[1] == 0 and r[2] == 0)]
    lowest = min(rated, key=lambda r: (r[1],int(r[0])))
    mean = sum(r[1] for r in rated)/len(rated)
    weighted = sum(r[1]*r[2] for r in rated)/sum(r[2] for r in rated)
    answer = dict(rated_apps=len(rated),unrated_apps=len(rows)-len(rated),rating_count_total=sum(r[2] for r in rated),lowest_app_id=lowest[0],
                  lowest_recorded_score=round(float(lowest[1]),5),mean_app_rating=round(float(mean),5),
                  rating_weighted_score=round(float(weighted),5))
    sql_n, sql_min = con.execute("""SELECT count(*), min(CAST(averageUserRating AS DOUBLE))
      FROM app_catalog_itunes_search_api WHERE primaryGenreName='Productivity'
      AND NOT(CAST(averageUserRating AS DOUBLE)=0 AND CAST(userRatingCount AS BIGINT)=0)""").fetchone()
    assert sql_n == len(rated) and sql_min == float(lowest[1])
    raw = [r for r in itunes_records() if r['primaryGenreName']=='Productivity']
    raw_rated = [r for r in raw if not (r['averageUserRating']==0 and r['userRatingCount']==0)]
    return answer, {
        "rating_eligibility": fp(len(rated),len(rows),"rated versus catalog apps"),
        "minimum_rating": fp(answer['lowest_recorded_score'],round(float(min(r[1] for r in numeric)),5),"sentinel minimum",0.000005),
        "unweighted_mean": fp(answer['mean_app_rating'],round(float(sum(r[1] for r in numeric)/len(numeric)),5),"mean including unrated apps",0.000005),
        "rating_weighting": fp(answer['rating_weighted_score'],answer['mean_app_rating'],"rating-weighted versus app mean",0.000005),
        "response_duplicates": fp(len(rated),len(raw_rated),"unique rated apps versus responses")}, {}


def drama_activity(con):
    doc = source("documents/content_interaction/movielens_small/ml_latest_small_readme.html").read_text()
    assert 'Timestamps represent seconds' in doc
    con.execute("""CREATE TEMP VIEW drama AS SELECT DISTINCT movieId FROM content_interaction_movielens_small
      WHERE title IS NOT NULL AND list_contains(string_split(genres,'|'),'Drama')""")
    con.execute("""CREATE TEMP VIEW recent_drama AS SELECT r.* FROM content_interaction_movielens_small r
      SEMI JOIN drama d USING(movieId)
      WHERE to_timestamp(CAST(timestamp AS BIGINT)) AT TIME ZONE 'Asia/Singapore' >= TIMESTAMP '2017-01-01'
        AND to_timestamp(CAST(timestamp AS BIGINT)) AT TIME ZONE 'Asia/Singapore' < TIMESTAMP '2019-01-01'""")
    n, movies, users, mean = con.execute("""SELECT count(*),count(DISTINCT movieId),count(DISTINCT userId),
      avg(CAST(rating AS DOUBLE)) FROM recent_drama WHERE rating IS NOT NULL""").fetchone()
    tags = con.execute("SELECT count(*) FROM recent_drama WHERE tag IS NOT NULL").fetchone()[0]
    naive_n, naive_mean = con.execute("SELECT count(*),avg(coalesce(CAST(rating AS DOUBLE),0)) FROM recent_drama").fetchone()
    naive_ms = con.execute("""SELECT count(*) FROM content_interaction_movielens_small r SEMI JOIN drama USING(movieId)
      WHERE rating IS NOT NULL AND extract(year FROM to_timestamp(CAST(timestamp AS BIGINT)/1000)
      AT TIME ZONE 'Asia/Singapore') BETWEEN 2017 AND 2018""").fetchone()[0]
    movie_ids = {r[0] for r in con.execute("SELECT movieId,genres FROM content_interaction_movielens_small WHERE title IS NOT NULL").fetchall() if 'Drama' in (r[1] or '').split('|')}
    py = [r for r in con.execute("SELECT movieId,userId,rating,timestamp FROM content_interaction_movielens_small WHERE rating IS NOT NULL").fetchall()
          if r[0] in movie_ids and dt.datetime.fromtimestamp(int(r[3]),ZoneInfo('Asia/Singapore')).year in (2017,2018)]
    assert (len(py),len({r[0] for r in py}),len({r[1] for r in py})) == (n,movies,users)
    assert round(sum(float(r[2]) for r in py)/len(py),5)==round(mean,5)
    answer = dict(recent_rating_count=n,rated_movies=movies,active_users=users,mean_rating=round(mean,5),excluded_tag_rows=tags)
    return answer, {
        "rating_grain": fp(n,naive_n,"recent Drama ratings versus timestamped rows"),
        "timestamp_unit": fp(n,naive_ms,"seconds versus milliseconds"),
        "rating_mean": fp(answer['mean_rating'],round(naive_mean,5),"rating mean with tag nulls as zero",0.000005),
        "rated_movies": fp(movies,None,"Drama titles with recent ratings"),
        "active_users": fp(users,None,"recent Drama raters"),
        "excluded_tags": fp(tags,None,"recent Drama tags")}, {}


def fdroid_risk(con):
    payload = json.loads(source('datasets/app_catalog/raw/fdroid_catalog/index-v1.json').read_text())
    apps = payload['apps']
    assert len({a['packageName'] for a in apps}) == len(apps)
    network = {a['packageName'] for a in apps if 'NonFreeNet' in (a.get('antiFeatures') or [])}
    tracking = {a['packageName'] for a in apps if 'Tracking' in (a.get('antiFeatures') or [])}
    flagged = network | tracking
    versions = sum(len(payload['packages'][k]) for k in flagged)
    all_versions = sum(len(vs) for vs in payload['packages'].values())
    proxy = con.execute("SELECT count(*) FROM app_catalog_fdroid_catalog WHERE lower(categories) LIKE '%internet%'").fetchone()[0]
    answer = dict(catalog_apps=len(apps),network_only_apps=len(network-tracking),tracking_only_apps=len(tracking-network),
                  both_flags_apps=len(network&tracking),flagged_app_share=round(len(flagged)/len(apps),5),flagged_archive_apks=versions)
    assert len(flagged)==sum(bool(set(a.get('antiFeatures') or []) & {'NonFreeNet','Tracking'}) for a in apps)
    return answer, {
        "catalog_apps": fp(len(apps),all_versions,"package versus archive denominator"),
        "network_only": fp(len(network-tracking),len(network),"exclusive versus inclusive network flags"),
        "tracking_only": fp(len(tracking-network),len(tracking),"exclusive versus inclusive tracking flags"),
        "overlap": fp(len(network&tracking),None,"apps carrying both flags"),
        "version_weighted_share": fp(answer['flagged_app_share'],round(versions/all_versions,5),"app versus APK weighted risk",0.000005),
        "category_proxy": fp(answer['flagged_app_share'],round(proxy/len(apps),5),"Internet category proxy",0.000005),
        "flagged_archives": fp(versions,len(flagged),"archived APKs versus flagged apps")}, {}


def taxonomy(con):
    book = openpyxl.load_workbook(source('documents/audience_taxonomy/iab_audience_taxonomy/audience-taxonomy-1.1-final.xlsx'),read_only=True,data_only=True)
    ws = book[next(n for n in book.sheetnames if n.strip()=='Purchase Intent Classification')]
    coded,group = [],None
    for code, desc, *_ in ws.iter_rows(values_only=True):
        code,desc = (str(x).strip() if x is not None else '' for x in (code,desc))
        if code == 'Code':
            continue
        if not code:
            if desc: group=desc
        else:
            coded.append((code,desc,group))
    assert len({r[0] for r in coded})==len(coded)
    future = [r for r in coded if r[2]=='Future Buyer Intent']
    high = [r[0] for r in future if r[1]=='High']
    high_value = [r[0] for r in coded if r[2]=='Past Purchase Value' and r[1]=='High Spender']
    nodes = con.execute('SELECT unique_id,parent_id,tier_1 FROM audience_taxonomy_iab_audience_taxonomy').fetchall()
    parents = {r[1] for r in nodes if r[1] is not None}
    purchase = [r for r in nodes if r[2]=='Purchase Intent*']
    leaves = [r for r in purchase if r[0] not in parents]
    workbook_purchase = {str(r[1]) for r in book['Consolidated'].iter_rows(values_only=True) if r[4]=='Purchase Intent*'}
    assert workbook_purchase == {r[0] for r in purchase}
    assert len(high)==len(high_value) and high and high_value
    answer = dict(purchase_leaf_nodes=len(leaves),internal_purchase_nodes=len(purchase)-len(leaves),
                  classification_code_count=len(coded),future_intent_codes=sorted(r[0] for r in future),
                  high_intent_code=high[0],high_value_code=high_value[0])
    header_inclusive=sum(bool(r[0]) for r in ws.iter_rows(values_only=True))
    return answer, {
        "purchase_leaves": fp(len(leaves),len(purchase),"terminal versus all purchase nodes"),
        "internal_nodes": fp(len(purchase)-len(leaves),None,"nonterminal purchase nodes"),
        "classification_codes": fp(len(coded),header_inclusive,"codes versus header-inclusive count"),
        "future_levels": fp(len(future),len(coded),"future intent versus all extension dimensions"),
        "high_matches": fp(len(high),sum('High' in r[1] for r in coded),"future High versus text substring")}, {}


def itunes_records():
    pattern = 'datasets/app_catalog/raw/itunes_search_api/*.json'
    resolved = str(source(pattern))
    paths = sorted(glob.glob(resolved)) if glob.has_magic(resolved) else [resolved]
    assert paths
    rows=[]
    for path in paths:
        rel = os.path.relpath(path, ROOT/'output')
        actual = source(rel) if glob.has_magic(resolved) else Path(path)
        payload=json.loads(actual.read_text())
        assert isinstance(payload,list)
        rows.extend(payload)
    return rows


def genre_reconciliation(con):
    rows=itunes_records()
    counts=Counter(r['primaryGenreName'] for r in rows)
    genre,n=min(counts.items(),key=lambda kv:(-kv[1],kv[0]))
    identities={str(r['trackId']) for r in rows}
    winner_ids={str(r['trackId']) for r in rows if r['primaryGenreName']==genre}
    db=dict(con.execute('SELECT primaryGenreName,count(*) FROM app_catalog_itunes_search_api GROUP BY primaryGenreName').fetchall())
    assert sum(db.values())==len(identities) and db[genre]==len(winner_ids)
    by_id=defaultdict(set)
    for r in rows: by_id[str(r['trackId'])].add(r['primaryGenreName'])
    assert all(len(v)==1 for v in by_id.values())
    raw_share=n/len(rows)
    entity_share=len(winner_ids)/len(identities)
    answer=dict(largest_genre=genre,largest_genre_records=n,largest_genre_share=round(raw_share,5),
                total_response_records=len(rows),distinct_app_count=len(identities),
                unique_apps_in_genre=len(winner_ids),duplicate_occurrences=len(rows)-len(identities),
                share_uplift_pp=round((raw_share-entity_share)*100,5))
    return answer, {
        "genre_records": fp(n,db[genre],"genre response occurrences versus entities"),
        "genre_share": fp(answer['largest_genre_share'],round(entity_share,5),"raw versus unique genre share",0.000005),
        "duplicate_occurrences": fp(answer['duplicate_occurrences'],sum(len([r for r in rows if str(r['trackId'])==key])>1 for key in identities),"extra occurrences versus repeated identities"),
        "genre_entities": fp(len(winner_ids),None,"unique winning-genre apps"),
        "share_uplift": fp(answer['share_uplift_pp'],round((raw_share-entity_share),5),"percentage points versus fraction",0.000005)}, {}


FUNCTIONS={'06':evaluation,'09':recency,'14':summary_repair,'16':sports_reach,'19':relevance,
           '22':ratings_portfolio,'23':drama_activity,'b05':fdroid_risk,'b07':taxonomy,'b08':genre_reconciliation}


def run(suffix, artifact=None):
    with connect() as con:
        answer,fingerprints,extra = FUNCTIONS[suffix](con,artifact) if suffix=='09' else FUNCTIONS[suffix](con)
    return dict(task_id=SCENARIO+'.'+suffix,answer=answer,fingerprints=fingerprints,**extra)


def main(suffix):
    artifact = sys.argv[sys.argv.index('--artifact')+1] if '--artifact' in sys.argv else None
    print(json.dumps(run(suffix,artifact),sort_keys=True,separators=(',',':')))
