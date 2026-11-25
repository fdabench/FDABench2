import argparse
import json
import os
import sys
import time
from pathlib import Path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--session")
    ap.add_argument("--max-tools", type=int, default=60)
    ap.add_argument("--usage", default="deepagent_usage.json")
    a = ap.parse_args()
    solve = Path.cwd()
    log = open(solve / "deepagent.log", "a")

    def L(*x):
        print(*x, file=log, flush=True)
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
    from langchain_core.load import dumpd, load
    from deepagents import create_deep_agent
    from deepagents.backends import LocalShellBackend
    llm = ChatOpenAI(model=a.model, base_url=a.base_url, api_key=os.environ.get("MODEL_API_KEY", ""), temperature=0, max_retries=5, timeout=600,
                     stream_usage=True, extra_body={"usage": {"include": True}})
    backend = LocalShellBackend(root_dir=str(solve), virtual_mode=False, timeout=300, max_output_bytes=60000, inherit_env=True)
    agent = create_deep_agent(model=llm, backend=backend, system_prompt=(
        "You are a careful data analyst working in a data workspace. Inspect the workspace with the file and shell tools (python3 with duckdb and "
        "pandas is available; DuckDB views use relative paths, so chdir to the workspace root before querying), verify numbers by re-querying, "
        "write the answer file exactly as the request specifies, and finish with a short final report."))
    messages = []
    if a.session and os.path.exists(a.session):
        try:
            messages = load(json.load(open(a.session)))
        except Exception as e:
            L("session load failed", repr(e)[:200])
    messages = list(messages) + [HumanMessage(content=open(a.prompt).read())]
    cost = {"tool_calls": 0, "calls": [], "model": a.model}
    t0 = time.time()
    capfail = False
    final = ""
    msgs = messages
    try:
        for state in agent.stream({"messages": messages}, config={"recursion_limit": 2 * a.max_tools + 20}, stream_mode="values"):
            if state.get("messages"):
                msgs = state["messages"]
    except Exception as e:
        err = repr(e)[:400]
        L("agent error", err)
        capfail = any(s in err for s in ("APIConnectionError", "RateLimit", "502", "503", "504", "529", "Timeout"))
    n_prev = len(messages) - 1
    for m in msgs[n_prev:]:
        if isinstance(m, AIMessage):
            u = m.usage_metadata or {}
            cost["calls"].append({"input_tokens": int(u.get("input_tokens") or 0), "output_tokens": int(u.get("output_tokens") or 0),
                                  "cached_input_tokens": int(((u.get("input_token_details") or {}).get("cache_read")) or 0)})
            cost["tool_calls"] += len(m.tool_calls or [])
            final = m.content if isinstance(m.content, str) and m.content else final
            for tc in (m.tool_calls or []):
                L(f"[{cost['tool_calls']}] {tc.get('name')} {json.dumps(tc.get('args'), ensure_ascii=False)[:300]}")
        elif isinstance(m, ToolMessage):
            L(" ->", str(m.content)[:600])
    cost["wall_ms_total"] = int((time.time() - t0) * 1000)
    cost["steps"] = len(msgs) - n_prev
    json.dump(cost, open(solve / a.usage, "w"), indent=1)
    (solve / "last.md").write_text(final if isinstance(final, str) else json.dumps(final))
    if a.session:
        json.dump(dumpd(list(msgs)), open(a.session, "w"))
    sys.exit(75 if capfail else 0)

if __name__ == "__main__":
    main()
