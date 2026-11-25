#!/usr/bin/env python3
"""Broken review transform supplied for repair."""
import json
import sys


def transform_records(records):
    result = []
    for review in records:
        # Loud break: most source records omit hardware entirely.
        row = {
            "recommendationid": review["recommendationid"],
            "review": review.get("review"),
            "voted_up": review.get("voted_up"),
            "steam_purchase": review.get("steam_purchase"),
            "received_for_free": review.get("received_for_free"),
            "hardware": review["hardware"],
        }
        author = review.get("author") or {}
        # Silent break: an omitted deck-playtime key is fabricated as zero.
        row["deck_playtime_at_review"] = author.get("deck_playtime_at_review", 0)
        result.append(row)
    return result


def transform_file(path):
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    records = payload.get("reviews", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("expected a list of review records or an API payload with reviews")
    return transform_records(records)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: reviews_transform_broken.py INPUT.json")
    json.dump(transform_file(sys.argv[1]), sys.stdout, sort_keys=True, separators=(",", ":"))
    sys.stdout.write("\n")
