-- Certified metric: current-impression clicks per news category (MIND).
-- Rule: an impression row's click label is the event for that impression;
-- news_his is the user's PRIOR click history and is never counted as a current click.
WITH staged AS (
    SELECT
        imp_id,
        news_id,
        cat,
        TRIM(click) AS click_label
    FROM content_interaction_mind_news_rec
),
impressions AS (
    -- impression grain only: article-catalog rows carry no click label
    SELECT imp_id, news_id, cat, click_label
    FROM staged
    WHERE click_label IS NOT NULL
),
current_clicks AS (
    -- the event is the click label of this impression; news_his is deliberately ignored
    SELECT cat, CASE WHEN click_label = '1' THEN 1 ELSE 0 END AS is_click
    FROM impressions
)
SELECT cat, SUM(is_click)::DOUBLE AS value
FROM current_clicks
GROUP BY cat
