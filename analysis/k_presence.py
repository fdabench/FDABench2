import argparse
import collections
import concurrent.futures as cf
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("FDABENCH2_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT))
from fdabench2.config import RUNS
from fdabench2.tasks import understanding_events

ARMS = {"C1": ("C1.M1", False), "M1": ("C2.M1", False), "M3": ("C2.M3", False), "M3noK": ("C2.M3noK", False), "mem0": ("C2.mem0", True), "zep": ("C2.zep", True)}
TEXT = (".md", ".txt", ".py", ".sql", ".json", ".csv", ".yaml", ".yml")
MAXC = 400_000
PROMPT = """A data agent kept the memory below from earlier work in a data workspace. We test whether one piece of knowledge, K, reached this memory.

K: {k}

Label the memory:
- "stated": the memory states K or a paraphrase of it (the rule, exception, mapping or value K describes).
- "applied": the memory does not state K as a rule, but it contains the specific facts, values, filters, joins or code that follow from K, so an agent that follows the memory would act consistently with K on a new question about the same data.
- "absent": neither; mentioning the same tables or columns without K's content is "absent".
Answer STRICT JSON: {{"label": "stated"|"applied"|"absent", "evidence": "the memory text that carries K, or empty"}}.

Memory:
{mem}"""

def call(base, key, model, text):
    body = {"model": model, "messages": [{"role": "user", "content": text}], "response_format": {"type": "json_object"}}
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    err = None
    for a in range(5):
        try:
            r = json.load(urllib.request.urlopen(req, timeout=300))
            return json.loads(r["choices"][0]["message"]["content"])
        except Exception as e:
            err = e
            time.sleep(5 + 10 * a)
    return {"error": repr(err)[:200]}

def memory_text(d):
    parts = []
    if (d / "experience.md").exists():
        parts.append((d / "experience.md").read_text(errors="replace"))
    if (d / "annex").is_dir():
        for p in sorted((d / "annex").rglob("*")):
            if p.is_file() and p.suffix.lower() in TEXT and p.stat().st_size < 200_000:
                parts.append(f"\n--- annex file {p.relative_to(d / 'annex')} ---\n" + p.read_text(errors="replace"))
    return "\n".join(parts)

def passed(d):
    try:
        return int(bool(json.load(open(d / "record.json")).get("det_pass")))
    except Exception:
        return None

def jobs(label, seed):
    for e in understanding_events():
        for arm, (cell, per_target) in ARMS.items():
            root = RUNS / label / "understanding" / e["event_id"] / cell / f"s{seed}"
            tds = [root / t for t in e["targets"] if (root / t / "record.json").exists()]
            if not tds:
                continue
            for td in (tds if per_target else tds[:1]):
                yield f"{arm}|{e['event_id']}|{td.name if per_target else '*'}", arm, e, td, [td] if per_target else tds

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--seed", default="1")
    ap.add_argument("--judge", default="openai/gpt-6-sol")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out")
    a = ap.parse_args()
    base, key = os.environ["MODEL_BASE_URL"], os.environ["MODEL_API_KEY"]
    out = Path(a.out or ROOT / "results" / f"k_presence_{a.label}.json")
    done = json.load(open(out)) if out.exists() else {}
    queue = []
    for k, arm, e, td, tds in jobs(a.label, a.seed):
        mem = memory_text(td)
        if k in done and done[k].get("chars") == len(mem) and "error" not in done[k]:
            continue
        queue.append((k, arm, e, tds, mem))
    print(f"{len(queue)} memories to judge ({len(done)} done)", flush=True)

    def one(j):
        k, arm, e, tds, mem = j
        res = {"label": "absent", "evidence": ""} if not mem.strip() else call(base, key, a.judge, PROMPT.format(k=e["knowledge"], mem=mem[:MAXC]))
        lab = res.get("label") if res.get("label") in ("stated", "applied", "absent") else None
        return k, {"arm": arm, "event": e["event_id"], "targets": [t.name for t in tds], "det_pass": [passed(t) for t in tds], "chars": len(mem), "label": lab,
                   "evidence": (res.get("evidence") or "")[:400], "judge": a.judge, **({"error": res["error"]} if "error" in res else {})}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, (k, res) in enumerate(ex.map(one, queue), 1):
            done[k] = res
            if i % 25 == 0:
                json.dump(done, open(out, "w"), indent=1, ensure_ascii=False)
    json.dump(done, open(out, "w"), indent=1, ensure_ascii=False)
    by = collections.defaultdict(list)
    for v in done.values():
        if v.get("label"):
            by[v["arm"]].append(v)
    for arm in ARMS:
        vs = by.get(arm)
        if not vs:
            continue
        yes = [x for v in vs if v["label"] != "absent" for x in v["det_pass"] if x is not None]
        no = [x for v in vs if v["label"] == "absent" for x in v["det_pass"] if x is not None]
        acc = lambda xs: f"{sum(xs) / len(xs):.2f}" if xs else "--"
        print(f"{arm:6s} judged {len(vs):4d}  stated {sum(v['label'] == 'stated' for v in vs) / len(vs):.2f}  applied {sum(v['label'] == 'applied' for v in vs) / len(vs):.2f}  "
              f"accuracy with K in memory {acc(yes)}, without {acc(no)}")

if __name__ == "__main__":
    main()
