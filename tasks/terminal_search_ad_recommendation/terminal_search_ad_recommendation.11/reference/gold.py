import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/terminal_search_ad_recommendation")
db = "output/duckdb/terminal_search_ad_recommendation.duckdb"
con = duckdb.connect(db, read_only=True)

impression_rows, current_clicks, history_tokens, blank_histories = con.execute("""
    SELECT
      count(*) FILTER (WHERE click IS NOT NULL),
      count(*) FILTER (WHERE click = '1'),
      coalesce(sum(CASE WHEN news_his IS NOT NULL AND news_his <> ''
                        THEN length(news_his) - length(replace(news_his, '^', '')) + 1
                        ELSE 0 END), 0),
      count(*) FILTER (WHERE news_his IS NULL OR news_his = '')
    FROM content_interaction_mind_news_rec
    WHERE click IS NOT NULL
""").fetchone()
assert impression_rows == 200000
assert current_clicks == 8032
assert history_tokens == 5024228
assert blank_histories == 4894

naive_current_plus_history = current_clicks + history_tokens
assert naive_current_plus_history == 5032260
assert naive_current_plus_history != current_clicks
naive_impression_rows = con.execute(
    "SELECT count(*) FROM content_interaction_mind_news_rec"
).fetchone()[0]
assert naive_impression_rows == 265238
assert naive_impression_rows != impression_rows

rows = con.execute("""
    SELECT click, news_his
    FROM content_interaction_mind_news_rec
    WHERE click IS NOT NULL
    ORDER BY imp_id, news_id
""").fetchall()
assert len(rows) == impression_rows
py_clicks = sum(1 for click, _ in rows if click == '1')
py_history_tokens = sum(
    len(history.split('^')) for _, history in rows if history not in (None, '')
)
assert py_clicks == current_clicks
assert py_history_tokens == history_tokens

answer = {
    "current_event_definition": "Event outcome",
    "history_definition": "User context",
    "history_context_relation": True,
    "impression_rows": impression_rows,
    "current_clicks": current_clicks,
    "history_tokens": history_tokens,
}
fingerprints = {
    "impression_rows": {"correct": impression_rows, "naive": naive_impression_rows, "tol": 0, "context": "impression rows"},
    "current_clicks": {"correct": current_clicks, "naive": naive_current_plus_history, "tol": 0, "context": "current clicks"},
    "history_tokens": {"correct": history_tokens, "naive": None, "tol": 0, "context": "history tokens"},
    "blank_histories": {"correct": blank_histories, "naive": None, "tol": 0, "context": "blank histories"},
}
print(json.dumps({
    "task_id": "terminal_search_ad_recommendation.11",
    "answer": answer,
    "cross_check": "agree:SQL aggregate and ordered-row Python recount",
    "fingerprints": fingerprints,
}, separators=(",", ":")))
