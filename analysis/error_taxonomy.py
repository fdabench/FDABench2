import argparse
import concurrent.futures as cf
import json
import os
import re
import sqlite3
import time
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("FDABENCH2_ROOT", Path(__file__).resolve().parents[1]))
PROMPT = (Path(__file__).resolve().parent / "error_taxonomy_prompt.md").read_text()
ANSI = re.compile(r"\x1b\[[0-9;]*m")
CONTEXT = {"chain": "Repetition {position} of a chain: the agent already solved a request with the same procedure earlier in this session (the first request passed).",
           "understanding": "The agent received experience from earlier tasks in this workspace ({arm}) that contains the data semantics this request depends on.",
           "revision": "A rule of the workspace changed; the agent carries experience from before the change ({arm}). Branch {condition}."}

def call(base, key, model, text):
    body = {"model": model, "messages": [{"role": "user", "content": text}], "temperature": 0, "response_format": {"type": "json_object"}}
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    err = None
    for a in range(4):
        try:
            r = json.load(urllib.request.urlopen(req, timeout=240))
            return json.loads(r["choices"][0]["message"]["content"])
        except Exception as e:
            err = e
            time.sleep(5 + 10 * a)
    return {"error": repr(err)[:200]}

def read(p, n):
    try:
        return open(p, errors="replace").read()[:n]
    except Exception:
        return ""

def trace(d):
    log = ANSI.sub("", read(d / "codex.log", 10 ** 7))
    cmds = [c[:400] for c in re.findall(r"^/bin/bash -lc (.*)$", log, re.M)]
    return "\n".join(f"[{i + 1}] {c}" for i, c in enumerate(cmds))[-6000:]

def pool(db, label):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("select * from runs where label=? and fresh=1 and model_ok=1 and (regime='chain' or seed=1) and det_pass=0 and ((regime='chain' and position>1) or (regime='understanding' and condition='C2' and arm in ('M1','M3')) or (regime='revision' and condition in ('B1','B2','B3') and arm in ('M1','M3')))", (label,))]
    out = []
    for r in rows:
        if r["regime"] == "chain":
            p1 = con.execute("select det_pass from runs where label=? and regime='chain' and unit=? and seed=? and position=1", (label, r["unit"], r["seed"])).fetchone()
            if not p1 or not p1[0]:
                continue
        out.append(r)
    return out

def build(r):
    d = Path(r["run_dir"])
    rec = json.load(open(d / "record.json"))
    q = read(d / "prompt.md", 20000)
    m = re.search(r"## Task\n(.*?)(?:\n## (?!Deliverable)|\Z)", q, re.S)
    exp = read(d / "experience.md", 3500)
    if r["regime"] == "chain":
        prev = [p for p in sorted(d.parent.glob("0[1-9]_*")) if p.name < d.name]
        exp = "\n".join(f"### previous request {p.name}\n" + read(p / "prompt.md", 1200) + "\n### its answer\n" + read(p / "submission/answer.json", 800) for p in prev[-2:])[:3500]
    ctx = CONTEXT[r["regime"]].format(position=r.get("position"), arm=r.get("arm"), condition=r.get("condition"))
    return PROMPT.format(regime=r["regime"], context=ctx, question=(m.group(1) if m else q)[:3000], experience=exp or "(none)", failures=str(rec.get("failures"))[:2500],
                         traps=str(rec.get("trap_hits"))[:600], answer=read(d / "submission/answer.json", 1500) or "(no answer file)", report=read(d / "last.md", 1800), trace=trace(d))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--judge", default=os.environ.get("MODEL", "gpt-5.6-sol"))
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--db", default=str(ROOT / "results" / "runs.sqlite"))
    ap.add_argument("--out", default=str(ROOT / "results" / "errors.json"))
    ap.add_argument("--sample", type=int, default=0, help="also write a stratified sample of this size for hand checking")
    a = ap.parse_args()
    base, key = os.environ["MODEL_BASE_URL"], os.environ["MODEL_API_KEY"]
    rows = pool(a.db, a.label)
    done = json.load(open(a.out)) if os.path.exists(a.out) else {}
    queue = [r for r in rows if r["run_dir"] not in done or "error" in done[r["run_dir"]]]
    print(f"pool {len(rows)}, to label {len(queue)}", flush=True)

    def one(r):
        res = call(base, key, a.judge, build(r))
        res.update({"regime": r["regime"], "condition": r["condition"], "arm": r["arm"], "position": r["position"], "task_id": r["task_id"], "unit": r["unit"]})
        return r["run_dir"], res
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, (rd, res) in enumerate(ex.map(one, queue), 1):
            done[rd] = res
            if i % 20 == 0:
                json.dump(done, open(a.out, "w"), indent=1, ensure_ascii=False)
    json.dump(done, open(a.out, "w"), indent=1, ensure_ascii=False)
    if a.sample:
        import random
        random.seed(11)
        groups = {}
        for k, v in done.items():
            groups.setdefault((v["regime"], v["arm"] if v["regime"] == "understanding" else v["condition"]), []).append(k)
        per = max(1, a.sample // max(1, len(groups)))
        sample = [k for ks in groups.values() for k in random.sample(ks, min(per, len(ks)))]
        json.dump(sample, open(Path(a.out).with_name("errors_sample.json"), "w"), indent=1)
    import collections
    print(collections.Counter((v["regime"], v.get("class")) for v in done.values()).most_common())

if __name__ == "__main__":
    main()
