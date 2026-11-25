import glob
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from . import trace
from .experience import NEW_REQUEST
from .tasks import prices

ANSI = re.compile(r"\x1b\[[0-9;]*m")
SID = re.compile(r"session id:\s*([0-9a-f-]{36})")
BOUNDARY = NEW_REQUEST.strip().splitlines()[0]
EMPTY = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "ctx0_tokens": None, "tool_calls": 0}

def price(model, u):
    p = prices()
    pr = p.get(model) or p.get((model or "").split("/")[-1]) or {"input": 0, "cached_input": 0, "output": 0}
    unc = max(0, u["input_tokens"] - u["cached_input_tokens"])
    usd = (unc * pr["input"] + u["cached_input_tokens"] * pr["cached_input"] + u["output_tokens"] * pr["output"]) / 1e6
    nc = (u["input_tokens"] * pr["input"] + u["output_tokens"] * pr["output"]) / 1e6
    return round(usd, 4), round(nc, 4)

def wall_ms(d):
    try:
        return int((Path(d) / ".ended_ms").read_text()) - int((Path(d) / ".started_ms").read_text())
    except Exception:
        return None

def write(d, u, model, harness):
    u = dict(EMPTY, **u)
    usd, nc = price(model, u)
    out = {"input_tokens": u["input_tokens"], "cached_input_tokens": u["cached_input_tokens"], "uncached_input_tokens": max(0, u["input_tokens"] - u["cached_input_tokens"]),
           "output_tokens": u["output_tokens"], "total_tokens": u["input_tokens"] + u["output_tokens"], "ctx0_tokens": u.get("ctx0_tokens"),
           "tool_calls": u.get("tool_calls"), "wall_ms": wall_ms(d), "usd": usd, "usd_no_cache": nc, "model": model, "harness": harness}
    try:
        out.update(trace.counters(trace.commands(d, harness)))
    except Exception:
        out.update(sql_queries=None, code_runs=None, files_opened=None)
    out["ledger"] = {"solve": out["total_tokens"], "mine": 0, "manage": 0}
    json.dump(out, open(Path(d) / "cost.json", "w"), indent=1)
    return out

def record_model(d, default=None):
    try:
        return json.load(open(Path(d) / "record.json")).get("model") or default
    except Exception:
        return default

def codex_turns(rollout):
    turns, prev, boundary = [], None, False
    for line in open(rollout, errors="ignore"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        t, pl = d.get("type"), d.get("payload") or {}
        if t == "response_item" and pl.get("type") == "message" and pl.get("role") == "user":
            txt = "".join(c.get("text", "") for c in pl.get("content") or [] if isinstance(c, dict))
            if BOUNDARY in txt or not turns:
                boundary = True
        if t == "token_usage_record" or (t == "event_msg" and pl.get("type") == "token_count" and pl.get("info")):
            info = pl.get("info") if t == "event_msg" else pl
            tot = (info or {}).get("total_token_usage") or {}
            if not tot:
                continue
            cur = {k: tot.get(k, 0) or 0 for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
            delta = cur if prev is None else {k: cur[k] - prev[k] for k in cur}
            prev = cur
            last = (info or {}).get("last_token_usage") or {}
            turns.append({"delta": delta, "boundary": boundary, "ctx": (last.get("input_tokens") or 0) if last else None})
            boundary = False
    return turns

def codex_rollout(sid, near):
    for base in (Path(near), Path(near).parent):
        for p in (base / ".home/.codex/sessions").glob("*/*/*/rollout-*.jsonl"):
            if p.name[-42:-6] == sid:
                return p
    return None

def codex_tool_calls(d):
    n = 0
    for lg in Path(d).glob("codex*.log"):
        n += sum(1 for ln in ANSI.sub("", lg.read_text(errors="replace")).splitlines() if ln == "exec")
    return n

def codex(d, part=None):
    d = Path(d)
    sid = None
    f = d.parent / "session_id"
    if part and f.exists():
        sid = f.read_text().strip()
    if not sid and (d / "codex.log").exists():
        m = SID.search(ANSI.sub("", (d / "codex.log").read_text(errors="ignore")))
        sid = m.group(1) if m else None
    if not sid:
        return None
    rollout = codex_rollout(sid, d)
    if not rollout:
        return None
    turns = codex_turns(rollout)
    parts, ctxs, cur = [], [], None
    for t in turns:
        if t["boundary"] or cur is None:
            cur = {k: 0 for k in t["delta"]}
            parts.append(cur)
            ctxs.append(t.get("ctx"))
        for k in t["delta"]:
            cur[k] += t["delta"][k]
    i = (part or 1) - 1
    if i >= len(parts):
        return None
    u = dict(parts[i], ctx0_tokens=ctxs[i], tool_calls=codex_tool_calls(d))
    return write(d, u, record_model(d), "codex")

def pi(d, session=None, part=None):
    d = Path(d)
    if not session:
        c = sorted(glob.glob(str(d / ".pi_sessions" / "**" / "*.jsonl"), recursive=True), key=os.path.getmtime)
        session = c[-1] if c else None
    if not session:
        return None
    parts, cur, model = [], None, None
    for line in open(session, errors="ignore"):
        try:
            m = json.loads(line)
        except Exception:
            continue
        if m.get("type") != "message":
            continue
        msg = m.get("message") or {}
        if msg.get("role") == "user":
            txt = "".join(c.get("text", "") for c in msg.get("content", []) if isinstance(c, dict))
            if cur is None or BOUNDARY in txt:
                cur = dict(EMPTY)
                parts.append(cur)
        elif msg.get("role") == "assistant" and cur is not None:
            u = msg.get("usage") or {}
            inp, cr, cw, out = (u.get("input") or 0), (u.get("cacheRead") or 0), (u.get("cacheWrite") or 0), (u.get("output") or 0)
            cur["input_tokens"] += inp + cw + cr
            cur["cached_input_tokens"] += cr
            cur["output_tokens"] += out
            if cur["ctx0_tokens"] is None:
                cur["ctx0_tokens"] = inp + cw + cr
            cur["tool_calls"] += sum(1 for c in msg.get("content", []) if isinstance(c, dict) and c.get("type") == "toolCall")
            model = model or msg.get("model")
    i = (part or len(parts)) - 1
    if not parts or i >= len(parts):
        return None
    return write(d, parts[i], record_model(d, model), "pi")

def usage_file(d, name, harness):
    u = json.load(open(Path(d) / name))
    calls = u.get("calls") or []
    tot = {"input_tokens": sum(c["input_tokens"] for c in calls), "cached_input_tokens": sum(c["cached_input_tokens"] for c in calls),
           "output_tokens": sum(c["output_tokens"] for c in calls), "ctx0_tokens": calls[0]["input_tokens"] if calls else None, "tool_calls": u.get("tool_calls")}
    return write(d, tot, u.get("model") or record_model(d), harness)

def hermes(d, before=None):
    db = Path(d) / "hermes_state" / "state.db"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    r = con.execute("select coalesce(sum(input_tokens),0), coalesce(sum(cache_read_tokens),0), coalesce(sum(output_tokens),0), coalesce(sum(tool_call_count),0), max(model) from sessions").fetchone()
    con.close()
    t = {"unc": r[0], "cached": r[1], "out": r[2], "tools": r[3]}
    b = json.load(open(before)) if before else {}
    for k in ("unc", "cached", "out", "tools"):
        t[k] = int(t[k] or 0) - int(b.get(k) or 0)
    u = {"input_tokens": t["unc"] + t["cached"], "cached_input_tokens": t["cached"], "output_tokens": t["out"], "tool_calls": t["tools"], "ctx0_tokens": None}
    return write(d, u, r[4] or record_model(d), "hermes")

def hermes_snapshot(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    r = con.execute("select coalesce(sum(input_tokens),0), coalesce(sum(cache_read_tokens),0), coalesce(sum(output_tokens),0), coalesce(sum(tool_call_count),0) from sessions").fetchone()
    con.close()
    return {"unc": r[0], "cached": r[1], "out": r[2], "tools": r[3]}

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("solve_dir")
    ap.add_argument("--harness", default="codex")
    ap.add_argument("--part", type=int)
    ap.add_argument("--session")
    ap.add_argument("--before")
    ap.add_argument("--snapshot")
    a = ap.parse_args(argv)
    if a.snapshot:
        print(json.dumps(hermes_snapshot(a.snapshot)))
        return
    out = {"codex": lambda: codex(a.solve_dir, a.part), "pi": lambda: pi(a.solve_dir, a.session, a.part), "react": lambda: usage_file(a.solve_dir, "react_usage.json", "react"),
           "deepagent": lambda: usage_file(a.solve_dir, "deepagent_usage.json", "deepagent"),
           "spider": lambda: usage_file(a.solve_dir, "spider_usage.json", "spider"),
           "custom": lambda: usage_file(a.solve_dir, "agent_usage.json", "custom"), "hermes": lambda: hermes(a.solve_dir, a.before)}[a.harness]()
    print(json.dumps(out) if out else "no usage found", file=sys.stderr if not out else sys.stdout)

if __name__ == "__main__":
    main()
