import argparse
import json
import logging
import os
import subprocess
import sys
import time
import types
from pathlib import Path

logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
SPIDER = os.environ["SPIDER_AGENT_HOME"]
for name in ("dashscope", "groq", "google", "google.generativeai"):
    m = types.ModuleType(name)
    m.Groq = object
    m.configure = lambda **k: None
    sys.modules.setdefault(name, m)
sys.modules["google"].generativeai = sys.modules["google.generativeai"]
sys.path.insert(0, SPIDER)
import spider_agent.agent.agents as agents_mod
from spider_agent.agent.agents import PromptAgent
from spider_agent.envs.spider_agent import Spider_Agent_Env
from spider_agent.controllers.python import PythonController


class ExecShim:
    def __init__(self, root):
        self.attrs = {"Mounts": [{"Source": root}]}

    def exec_run(self, cmd, workdir=None):
        try:
            r = subprocess.run(cmd, cwd=workdir, capture_output=True, timeout=180)
            return r.returncode, r.stdout + r.stderr
        except subprocess.TimeoutExpired:
            return 124, b"Command timed out after 180 s."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--session")
    ap.add_argument("--max-tools", type=int, default=60)
    ap.add_argument("--usage", default="spider_usage.json")
    a = ap.parse_args()
    solve = str(Path.cwd())
    from openai import OpenAI
    client = OpenAI(api_key=os.environ.get("MODEL_API_KEY", ""), base_url=a.base_url, max_retries=0, timeout=600)
    cost = {"tool_calls": 0, "calls": [], "model": a.model, "partial": True}
    state = {"capfail": False}

    def call_llm(payload):
        msgs = [{"role": m["role"], "content": "".join(c.get("text", "") for c in m["content"]) if isinstance(m["content"], list) else m["content"]} for m in payload["messages"]]
        for attempt in range(6):
            try:
                r = client.chat.completions.create(model=a.model, messages=msgs, max_tokens=payload.get("max_tokens"), temperature=payload.get("temperature"),
                                                   top_p=payload.get("top_p"), stop=["Observation:"], extra_body={"usage": {"include": True}})
                u = r.usage
                det = getattr(u, "prompt_tokens_details", None)
                cost["calls"].append({"input_tokens": int(u.prompt_tokens or 0), "output_tokens": int(u.completion_tokens or 0),
                                      "cached_input_tokens": int(getattr(det, "cached_tokens", 0) or 0) if det else 0})
                json.dump(cost, open(Path(solve) / a.usage, "w"))
                return True, r.choices[0].message.content or ""
            except Exception as e:
                last = repr(e)[:300]
                if "context" in last.lower() and "length" in last.lower():
                    return False, "context_length_exceeded"
                time.sleep(5 + 10 * attempt)
        state["capfail"] = True
        raise SystemExit(75)

    agents_mod.call_llm = call_llm
    env = Spider_Agent_Env.__new__(Spider_Agent_Env)
    env.task_config = {"question": open(a.prompt).read(), "type": "Local"}
    env.controller = PythonController(container=ExecShim(solve), work_dir=solve)
    agent = PromptAgent(model=a.model, max_tokens=2500, top_p=0.9, temperature=0.5, max_memory_length=25, max_steps=a.max_tools)
    agent.work_dir = solve
    agent.set_env_and_task(env)
    if a.session and os.path.exists(a.session):
        try:
            agent.history_messages += json.load(open(a.session))
        except Exception:
            pass
    t0 = time.time()
    done, result = False, ""
    try:
        done, result = agent.run()
    except SystemExit as e:
        if e.code == 75:
            state["capfail"] = True
    except Exception as e:
        print("agent error", repr(e)[:300], file=sys.stderr)
    cost["stop"] = "terminate" if done else (str(result)[:80] or "step budget or parse failures")
    cost["steps"] = len(agent.actions)
    cost["tool_calls"] = sum(1 for x in agent.actions if x is not None)
    cost["wall_ms_total"] = int((time.time() - t0) * 1000)
    cost.pop("partial", None)
    json.dump(cost, open(Path(solve) / a.usage, "w"), indent=1)
    (Path(solve) / "last.md").write_text((agent.thoughts[-1] if agent.thoughts else "") + ("\n\nTerminate: " + str(result) if result else ""))
    with open(Path(solve) / "spider.log", "a") as log:
        for t, act, obs in zip(agent.thoughts, agent.actions, agent.observations):
            log.write(f"Obs: {str(obs)[:800]}\nThought: {str(t)[:600]}\nAction: {act}\n\n")
    if a.session:
        json.dump(agent.history_messages[1:], open(a.session, "w"))
    sys.exit(75 if state["capfail"] else 0)


if __name__ == "__main__":
    main()
