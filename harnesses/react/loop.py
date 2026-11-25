import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TOOLS = [
    {"type": "function", "function": {"name": "sql", "description": "Run a read-only DuckDB SQL query against the workspace database (views use relative paths; the cwd is the workspace root). Returns up to 60 rows as JSON.",
                                      "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a text file (workspace or working directory). Returns at most 12000 characters; use offset for more.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "offset": {"type": "integer"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "run_python", "description": "Run a Python snippet (cwd = working directory; duckdb/pandas available; 120 s limit). Returns stdout+stderr (last 6000 chars).",
                                      "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Write a file under the working directory (e.g. the answer file). Paths outside it are refused.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
]
SYSTEM = ("You are a careful data analyst. Use the tools to inspect the workspace and compute the answer; verify numbers by re-querying; "
          "then write the answer file with write_file exactly as the request specifies, and finish with a short final report.")

def chat(base_url, key, body, log):
    last = None
    for attempt in range(6):
        req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=600)), None
        except urllib.error.HTTPError as e:
            last = f"{e.code} {e.read()[:300]!r}"
            if e.code in (429, 500, 502, 503, 504, 529):
                time.sleep(5 + 10 * attempt)
                continue
            return None, "http:" + last
        except Exception as e:
            last = repr(e)[:300]
            time.sleep(5 + 10 * attempt)
        print("retry", attempt, last, file=log, flush=True)
    return None, "capacity:" + (last or "")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--session")
    ap.add_argument("--max-tools", type=int, default=60)
    ap.add_argument("--usage", default="react_usage.json")
    a = ap.parse_args()
    key = os.environ.get("MODEL_API_KEY", "")
    solve = Path.cwd()
    ws = Path(a.workspace)
    log = open(solve / "react.log", "a")

    def L(*x):
        print(*x, file=log, flush=True)
    cost = {"tool_calls": 0, "calls": [], "model": a.model}

    def run_tool(name, args):
        cost["tool_calls"] += 1
        try:
            if name == "sql":
                import duckdb
                cwd = os.getcwd()
                os.chdir(ws)
                try:
                    con = duckdb.connect(a.db, read_only=True)
                    cur = con.execute(args["query"])
                    rows = cur.fetchmany(60)
                    cols = [d[0] for d in cur.description or []]
                    con.close()
                finally:
                    os.chdir(cwd)
                return json.dumps({"columns": cols, "rows": [[(str(v) if not isinstance(v, (int, float, str, type(None))) else v) for v in r] for r in rows]}, ensure_ascii=False)[:20000]
            if name == "read_file":
                p = Path(args["path"])
                p = p if p.is_absolute() else (solve / p if (solve / p).exists() else ws / p)
                txt = p.read_text(errors="replace")
                off = int(args.get("offset") or 0)
                return txt[off:off + 12000] + ("" if off + 12000 >= len(txt) else f"\n...[{len(txt) - off - 12000} more chars]")
            if name == "run_python":
                r = subprocess.run([sys.executable, "-c", args["code"]], cwd=solve, capture_output=True, text=True, timeout=120)
                return (r.stdout + r.stderr)[-6000:]
            if name == "write_file":
                p = (solve / args["path"]).resolve()
                if not str(p).startswith(str(solve.resolve())):
                    return "refused: outside the working directory"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(args["content"])
                return f"wrote {p} ({len(args['content'])} chars)"
        except subprocess.TimeoutExpired:
            return "timeout (120 s)"
        except Exception as e:
            return f"error: {str(e)[:1500]}"
        return "unknown tool"

    messages = [{"role": "system", "content": SYSTEM}]
    if a.session and os.path.exists(a.session):
        try:
            messages = json.load(open(a.session))
        except Exception:
            pass
    messages.append({"role": "user", "content": open(a.prompt).read()})
    t0 = time.time()
    capfail = False
    steps = 0
    final = ""
    while cost["tool_calls"] < a.max_tools and steps < a.max_tools + 10:
        steps += 1
        out, err = chat(a.base_url, key, {"model": a.model, "messages": messages, "tools": TOOLS, "temperature": 0, "usage": {"include": True}}, log)
        if out is None:
            L("API error", err)
            capfail = str(err).startswith("capacity")
            break
        u = out.get("usage") or {}
        cost["calls"].append({"input_tokens": int(u.get("prompt_tokens") or 0), "output_tokens": int(u.get("completion_tokens") or 0),
                              "cached_input_tokens": int(((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)})
        json.dump(dict(cost, partial=True), open(solve / a.usage, "w"))
        msg = out["choices"][0]["message"]
        messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        calls = msg.get("tool_calls") or []
        if not calls:
            final = msg.get("content") or ""
            L("assistant:", final[:2000])
            break
        for c in calls:
            fn = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except Exception:
                args = {}
            res = run_tool(fn, args)
            L(f"[{cost['tool_calls']}] {fn} {json.dumps(args, ensure_ascii=False)[:300]}\n -> {res[:800]}")
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": res})
    cost["wall_ms_total"] = int((time.time() - t0) * 1000)
    json.dump(cost, open(solve / a.usage, "w"), indent=1)
    (solve / "last.md").write_text(final or next((m.get("content") or "" for m in reversed(messages) if m.get("role") == "assistant" and m.get("content")), ""))
    if a.session:
        json.dump(messages, open(a.session, "w"))
    sys.exit(75 if capfail else 0)

if __name__ == "__main__":
    main()
