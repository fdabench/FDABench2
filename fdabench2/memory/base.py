import json
import re
import shutil
import time
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")

class MemoryAdapter:
    name = "base"

    def __init__(self, state):
        self.state = Path(state)
        self.store = self.state / "adapter"
        self.store.mkdir(parents=True, exist_ok=True)
        self._stage, self._task = "init", None

    def frozen_dir(self):
        return self.state / "adapter_frozen"

    def active_dir(self, frozen):
        return self.frozen_dir() if frozen and self.frozen_dir().exists() else self.store

    def log_usage(self, **row):
        row.setdefault("ts", time.time())
        with (self.store / "usage.jsonl").open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def write_audit(self, audit, payload):
        if not audit:
            return
        p = Path(audit)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dict(payload, adapter=self.name, ts=time.time()), ensure_ascii=False, indent=1) + "\n")

    @staticmethod
    def final_report(run_dir):
        p = Path(run_dir) / "last.md"
        return p.read_text(errors="replace") if p.exists() else ""

    @staticmethod
    def work_log(run_dir, cap=20000):
        parts = []
        for lg in sorted(Path(run_dir).glob("codex*.log"), key=lambda f: (f.name != "codex.log", f.name)):
            mode, n_out, started = None, 0, False
            for raw in lg.read_text(errors="replace").splitlines():
                line = ANSI.sub("", raw).rstrip()
                if line in ("codex", "exec", "thinking", "user"):
                    mode, n_out, started = line, 0, True
                    continue
                if not started or not line or line.startswith("tokens used"):
                    continue
                if mode == "codex":
                    parts.append(line[:600])
                elif mode == "exec":
                    n_out += 1
                    if n_out == 1:
                        parts.append("$ " + line[:600])
                    elif n_out <= 7:
                        parts.append("  " + line[:240])
        text = "\n".join(parts)
        if len(text) > cap:
            text = text[: cap // 2] + "\n[...]\n" + text[-cap // 2:]
        final = MemoryAdapter.final_report(run_dir)
        return (("Work log:\n" + text + "\n\n") if text else "") + (("Final report:\n" + final) if final else "")

    def retrieve(self, space, task_id, frozen=False, audit=None):
        raise NotImplementedError

    def mount(self, run_dir, frozen=False):
        return None

    def write(self, run_dir, space, task_id):
        raise NotImplementedError

    def freeze(self):
        dst = self.frozen_dir()
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(self.store, dst)

def retry(fn, attempts=8):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            last = e
            msg = str(e)
            if i == attempts - 1 or not any(c in msg for c in ("429", "rate limit", "503", "502", "504", "Connection", "timed out", "Timeout", "validation error")):
                raise
            time.sleep(15 * (i + 1))
    raise last

def llm_settings():
    import os
    return {"model": os.environ.get("MEMORY_LLM_MODEL", "gpt-5.6-luna"), "base_url": os.environ.get("MEMORY_LLM_BASE_URL", os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")),
            "api_key": os.environ.get("MEMORY_LLM_API_KEY", os.environ.get("OPENAI_API_KEY", "")),
            "embed_model": os.environ.get("EMBED_MODEL", "text-embedding-3-small"), "embed_base_url": os.environ.get("EMBED_BASE_URL", os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")),
            "embed_api_key": os.environ.get("EMBED_API_KEY", os.environ.get("OPENAI_API_KEY", ""))}
