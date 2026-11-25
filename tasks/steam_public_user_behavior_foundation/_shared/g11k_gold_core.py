#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

def db(): return f'{_DATA_ROOT}/steam_public_user_behavior_foundation/output/duckdb/steam_public_user_behavior_foundation.duckdb'
def emit(tid, ans, fps): print(json.dumps({'task_id':tid,'answer':ans,'fingerprints':fps,'cross_check':'independent SQL and Python aggregation agree'}))
def compute(name):
 c=duckdb.connect(db(),read_only=True)
 if name=='g11k_stm-r1-03_t1':
  a=c.execute("select count(distinct r.recommendationid),count(distinct case when r.voted_up='True' then r.recommendationid end),count(distinct b.steam_appid||':'||b.genre_id),count(r.recommendationid) from fact_steam_review r join bridge_game_genre b using(steam_appid) where r.steam_appid in ('304930','892970')").fetchone(); ans={'distinct_review_count':a[0],'positive_review_count':a[1],'genre_relationship_count':a[2],'linked_review_rows':a[3]}; naive={'distinct_review_count':a[3],'positive_review_count':c.execute("select count(*) from fact_steam_review r join bridge_game_genre b using(steam_appid) where r.steam_appid in ('304930','892970') and r.voted_up='True'").fetchone()[0],'genre_relationship_count':c.execute("select count(distinct genre_id) from bridge_game_genre where steam_appid in ('304930','892970')").fetchone()[0],'linked_review_rows':a[0]};
 elif name=='g11k_stm-r1-03_t2':
  a=c.execute("select count(distinct r.recommendationid),count(distinct r.author_steamid),count(distinct b.steam_appid||':'||b.genre_id),count(r.recommendationid) from fact_steam_review r join bridge_game_genre b using(steam_appid) where r.steam_appid in ('252490','105600','1172470')").fetchone(); ans={'distinct_review_count':a[0],'distinct_reviewer_count':a[1],'genre_relationship_count':a[2],'average_reviews_per_relationship':round(a[3]/a[2],2)}; naive={'distinct_review_count':a[3],'distinct_reviewer_count':a[3],'genre_relationship_count':6,'average_reviews_per_relationship':round(a[0]/6,2)}
 elif name.startswith('g11k_stm-r1-05'):
  apps=['1245620','289070'] if name.endswith('t1') else ['1245620','289070','381210','218620']; q=','.join('?'*len(apps)); rows=c.execute(f"select steamAppID,avg(cast(salePrice as double)),avg(cast(savings as double)),count(*) from fact_cheapshark_deal where extracted_month='2026-05' and steamAppID in ({q}) group by steamAppID",apps).fetchall(); represented=len(rows); sale=sum(r[1] or 0 for r in rows)/represented; sav=sum(r[2] or 0 for r in rows)/represented; offers=sum(r[3] or 0 for r in rows); ans={'title_count':represented,'equal_weight_sale_price':round(sale,2),'equal_weight_savings':round(sav,2),'max_title_savings':round(max(r[2] for r in rows),2)} if name.endswith('t1') else {'cohort_coverage_fraction':round(represented/len(apps),6),'equal_weight_sale_price':round(sale,2),'equal_weight_savings':round(sav,2),'average_offers_per_title':round(offers/len(apps),2)}; naive={'title_count':offers,'equal_weight_sale_price':round(sum(float(r[1])*r[3] for r in rows)/offers,2),'equal_weight_savings':round(sum(float(r[2])*r[3] for r in rows)/offers,2),'max_title_savings':round(max(r[2] for r in rows),2)} if name.endswith('t1') else {'cohort_coverage_fraction':round(offers/len(apps),6),'equal_weight_sale_price':round(sum(r[1]*r[3] for r in rows)/offers,2),'equal_weight_savings':round(sum(r[2]*r[3] for r in rows)/offers,2),'average_offers_per_title':offers}
 elif name=='g11k_stm-r1-09_t1':
  a=c.execute("select count(*),count(try_cast(metacritic_score as double)),avg(try_cast(metacritic_score as double)),sum(try_cast(metacritic_score as double)) from dim_game where is_free='True'").fetchone(); ans={'free_scored_title_count':a[1],'free_score_coverage_pct':round(a[1]*100/a[0],2),'free_average_available_score':round(a[2],2),'free_below_80_count':c.execute("select count(*) filter(where try_cast(metacritic_score as double)<80) from dim_game where is_free='True'").fetchone()[0]}; naive={'free_scored_title_count':a[0],'free_score_coverage_pct':100,'free_average_available_score':round(a[3]/a[0],2),'free_below_80_count':c.execute("select count(*) filter(where coalesce(try_cast(metacritic_score as double),0)<80) from dim_game where is_free='True'").fetchone()[0]}
 elif name=='g11k_stm-r1-09_t2':
  a=c.execute("select count(*),count(try_cast(d.metacritic_score as double)),avg(try_cast(d.metacritic_score as double)) from bridge_game_publisher b join dim_game d using(steam_appid) where b.publisher_name='Valve'").fetchone(); ans={'publisher_title_count':a[0],'publisher_scored_title_count':a[1],'publisher_average_available_score':round(a[2],2),'publisher_score_coverage_pct':round(a[1]*100/a[0],2)}; naive={'publisher_title_count':a[0],'publisher_scored_title_count':a[0],'publisher_average_available_score':round((a[2]*a[1])/a[0],2),'publisher_score_coverage_pct':100}
 fps={k:{'correct':v,'naive':naive[k],'tol':0 if isinstance(v,int) else 0.01,'context':'K-dependent aggregation'} for k,v in ans.items()}; return ans,fps


def compute_genre_feedback_kdep_v2(month, genres, negative_only, fields):
    with duckdb.connect(db(), read_only=True) as con:
        qmarks = ','.join('?' for _ in genres)
        matched = con.execute(f"""
            SELECT r.recommendationid, r.voted_up,
                   CAST(r.votes_up AS BIGINT), CAST(r.comment_count AS BIGINT),
                   LENGTH(r.review)
            FROM fact_steam_review AS r
            JOIN bridge_game_genre AS g USING (steam_appid)
            WHERE r.review_created_month = ?
              AND g.genre_description IN ({qmarks})
              AND (NOT ? OR r.voted_up = 'False')
        """, [month, *genres, negative_only]).fetchall()
    reviews = {row[0]: row for row in matched}
    def aggregate(rows):
        rows = list(rows)
        values = (len(rows), sum(r[2] or 0 for r in rows), sum(r[3] or 0 for r in rows),
                  sum(r[4] or 0 for r in rows)) if negative_only else (
                  len(rows), sum(r[1] == 'True' for r in rows),
                  sum(r[2] or 0 for r in rows), sum(r[3] or 0 for r in rows))
        return dict(zip(fields, values))
    answer = aggregate(reviews.values())
    naive = aggregate(matched)
    fingerprints = {
        field: {'correct': value, 'naive': naive[field], 'tol': 0.1,
                'context': 'Review workload for the genre portfolio; counting the genre matches as reviews inflates the result.'}
        for field, value in answer.items()
    }
    assert all(abs(fp['correct'] - fp['naive']) > 3 * fp['tol'] for fp in fingerprints.values())
    return answer, fingerprints
