import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb
from pathlib import Path
DB=Path(f'{_DATA_ROOT}/terminal_search_ad_recommendation/output/duckdb/terminal_search_ad_recommendation.duckdb')
def con(): return duckdb.connect(str(DB),read_only=True)
def fp(c,n,ctx,tol=0): assert c!=n; return {'correct':c,'naive':n,'tol':tol,'context':ctx}
def task07():
 c=con(); total,corpus,imp,click=c.execute("select count(*),count(*) filter(where title is not null),count(*) filter(where click is not null),count(*) filter(where click='1') from content_interaction_mind_news_rec").fetchone(); rate=round(click/imp,5); return {'answer':{'corpus_rows':int(corpus),'impression_rows':int(imp),'click_events':int(click),'click_through_rate':rate,'relation_rows':int(total)},'fingerprints':{'denominator':fp(int(imp),int(total),'impression rows'),'ctr':fp(rate,round(click/total,5),'rate',0.000005)}}
def task08():
 c=con(); imp,click=c.execute("select count(*) filter(where click is not null),count(*) filter(where click='1') from content_interaction_mind_news_rec").fetchone(); rate=round(click/imp,5); return {'answer':{'click_events':int(click),'impression_denominator':int(imp),'click_through_rate':rate,'non_click_events':int(imp-click)},'fingerprints':{'ctr':fp(rate,round(click/265238,5),'rate',0.000005),'denominator':fp(int(imp),265238,'rows')}}
def task09():
 c=con(); n,avg=c.execute("select count(*),avg(cast(rating as double)) from content_interaction_movielens_small where rating is not null").fetchone(); tags=int(c.execute("select count(*) from content_interaction_movielens_small where tag is not null").fetchone()[0]); return {'answer':{'rating_rows':int(n),'mean_rating':round(float(avg),5),'tag_rows':tags,'rating_scope':'rating_observations_only'},'fingerprints':{'rating_population':fp(int(n),124003,'rows'),'scope':fp('rating_observations_only','all_union_rows','scope')}}
