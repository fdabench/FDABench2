#!/usr/bin/env python3
"""Reference repair for sparse Steam review JSON records.

The transform deliberately keeps optional keys optional: a key is copied only
when it was present in the source record.  All ordinary review fields are
shallow-copied unchanged.
"""
import json
import sys


def transform_records(records):
    out = []
    for source in records:
        row = dict(source)
        if isinstance(source.get("author"), dict):
            row["author"] = dict(source["author"])
        out.append(row)
    return out


def transform_file(path):
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    records = payload.get("reviews", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("expected a list of review records or an API payload with reviews")
    return transform_records(records)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: reviews_transform_fixed.py INPUT.json")
    json.dump(transform_file(sys.argv[1]), sys.stdout, sort_keys=True, separators=(",", ":"))
    sys.stdout.write("\n")
