#!/usr/bin/env python3
import csv, json, os, re, time, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TBL = os.path.join(ROOT, "output/datasets/steamspy_api/tables")
RAW = os.path.join(ROOT, "output/datasets/steamspy_api/raw")
DIMGAME = os.path.join(ROOT, "output/datasets/tables/dim_game.csv")
API = "https://steamspy.com/api.php?request=appdetails&appid="


def main():
    os.makedirs(TBL, exist_ok=True); os.makedirs(RAW, exist_ok=True)
    appids = [r["steam_appid"] for r in csv.DictReader(open(DIMGAME)) if r.get("steam_appid")]
    rows = []
    for aid in appids:
        try:
            req = urllib.request.Request(API + str(aid), headers={"User-Agent": "datacollect/steam"})
            d = json.loads(urllib.request.urlopen(req, timeout=25).read())
        except Exception as e:
            print(f"  {aid}: fail {str(e)[:40]}"); continue
        open(os.path.join(RAW, f"{aid}.json"), "w").write(json.dumps(d))
        own = (d.get("owners") or "").replace(",", "").split("..")
        lo = own[0].strip() if own else ""
        hi = own[1].strip() if len(own) > 1 else ""
        rows.append({"steam_appid": aid, "name": d.get("name", ""), "source": "steamspy",
                     "owners_low": lo, "owners_high": hi, "ccu": d.get("ccu", ""),
                     "players_forever": d.get("players_forever") or "",
                     "average_forever": d.get("average_forever", ""),
                     "positive": d.get("positive", ""), "negative": d.get("negative", ""),
                     "price_cents": d.get("price", ""), "initialprice_cents": d.get("initialprice", ""),
                     "discount_pct": d.get("discount", ""), "extracted_at": "2026-06-26"})
        print(f"  {aid} {d.get('name','')[:30]}: owners {lo}..{hi} ccu {d.get('ccu')} +{d.get('positive')}/-{d.get('negative')}", flush=True)
        time.sleep(1.2)
    cols = ["steam_appid", "name", "source", "owners_low", "owners_high", "ccu", "players_forever",
            "average_forever", "positive", "negative", "price_cents", "initialprice_cents",
            "discount_pct", "extracted_at"]
    with open(os.path.join(TBL, "fact_steamspy_metrics.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    open(os.path.join(ROOT, "output/datasets/steamspy_api/_manifest.jsonl"), "w").write(json.dumps(
        {"source_id": "steamspy_api", "slice_key": "2026-06", "status": "ok", "rows": len(rows),
         "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
    print(f"DONE fact_steamspy_metrics: {len(rows)} games ( second-source vs Steam review facts)")


if __name__ == "__main__":
    main()
