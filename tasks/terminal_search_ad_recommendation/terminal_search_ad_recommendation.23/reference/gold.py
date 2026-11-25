"""Repeat the exposure's MIND hour-domain and article-null audit for sports."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import re
import duckdb

os.chdir(f'{_DATA_ROOT}/terminal_search_ad_recommendation')
con = duckdb.connect('output/duckdb/terminal_search_ad_recommendation.duckdb', read_only=True)
rows = con.execute('''SELECT hour, click, title FROM content_interaction_mind_news_rec
                      WHERE cat = ?''', ['sports']).fetchall()
labels = sorted({hour for hour, click, _ in rows if click is not None and hour is not None})
article_nulls = sum(title is not None and hour is None for hour, _, title in rows)
count, nulls = con.execute('''SELECT count(DISTINCT hour) FILTER (WHERE click IS NOT NULL),
    count(*) FILTER (WHERE title IS NOT NULL AND hour IS NULL)
    FROM content_interaction_mind_news_rec WHERE cat = ?''', ['sports']).fetchone()
assert (len(labels), article_nulls) == (count, nulls)
semantics = ('Category' if labels and all(re.fullmatch(r'(?:[1-9]|1[0-2])(?:AM|PM)', x) for x in labels)
             else 'Timestamp data')
naive_count = len({re.sub(r'(AM|PM)$', '', x) for x in labels})
naive_nulls = sum(title is not None and hour is not None for hour, _, title in rows)
answer = dict(time_label_count=count, article_audit_rows=nulls,
              time_label_examples=labels[:3], time_semantics=semantics)
fingerprints = dict(time_label_count=dict(correct=count, naive=naive_count, tol=0, context='sports label domain'),
                    article_time_coverage=dict(correct=nulls, naive=naive_nulls, tol=0, context='sports article records'))
print(json.dumps(dict(task_id='terminal_search_ad_recommendation.23', answer=answer, fingerprints=fingerprints,
                     cross_check='Row-wise sports audit agrees with filtered SQL aggregates'), sort_keys=True))
