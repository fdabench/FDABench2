import json
import os
import shutil
from pathlib import Path
from .base import MemoryAdapter, llm_settings, retry
from ..tasks import question

class Adapter(MemoryAdapter):
    name = "mem0"

    def __init__(self, state):
        super().__init__(state)
        self.k = int(os.environ.get("MEMORY_TOPK", "10"))
        self._mem = {}

    def _config(self, root):
        s = llm_settings()
        return {"llm": {"provider": "openai", "config": {"model": s["model"], "openai_base_url": s["base_url"], "api_key": s["api_key"], "temperature": 0.0, "max_tokens": 4000}},
                "embedder": {"provider": "openai", "config": {"model": s["embed_model"], "embedding_dims": 1536, "openai_base_url": s["embed_base_url"], "api_key": s["embed_api_key"]}},
                "vector_store": {"provider": "chroma", "config": {"collection_name": "memory", "path": str(root / "chroma")}},
                "history_db_path": str(root / "history.db"), "version": "v1.1"}

    def _memory(self, root):
        key = str(root)
        if key not in self._mem:
            os.environ.setdefault("OPENAI_API_KEY", llm_settings()["api_key"] or "x")
            from mem0 import Memory
            m = Memory.from_config(self._config(root))
            self._wrap_usage(m)
            self._mem[key] = m
        return self._mem[key]

    def _wrap_usage(self, m):
        comp = getattr(getattr(getattr(getattr(m, "llm", None), "client", None), "chat", None), "completions", None)
        if comp is None or getattr(comp, "_wrapped", False):
            return
        orig, adapter = comp.create, self

        def create(*a, **kw):
            r = orig(*a, **kw)
            u = getattr(r, "usage", None)
            adapter.log_usage(stage=adapter._stage, task_id=adapter._task, model=kw.get("model"), input_tokens=getattr(u, "prompt_tokens", None), output_tokens=getattr(u, "completion_tokens", None))
            return r
        comp.create = create
        comp._wrapped = True

    def retrieve(self, space, task_id, frozen=False, audit=None):
        root = self.active_dir(frozen)
        self._stage, self._task = "search", task_id
        q = question(task_id)
        hits = []
        if (root / "chroma").exists():
            try:
                res = self._memory(root).search(q, filters={"user_id": space}, top_k=self.k, threshold=0.0)
                hits = res.get("results", res) if isinstance(res, dict) else res
            except Exception as e:
                self.write_audit(audit, {"task_id": task_id, "error": repr(e), "retrieved": []})
                return ""
        items = [(h.get("memory") or h.get("text") or "", h.get("score")) for h in hits if isinstance(h, dict)]
        self.write_audit(audit, {"task_id": task_id, "query": q, "k": self.k, "retrieved": [{"memory": t, "score": s} for t, s in items]})
        if not items:
            return ""
        return "## Memories from your prior work in this workspace (Mem0)\n" + "\n".join(f"- {t}" for t, _ in items)

    def write(self, run_dir, space, task_id):
        self._stage, self._task = "add", task_id
        t = self.work_log(Path(run_dir), cap=60000)
        if not t:
            return
        msgs = [{"role": "user", "content": question(task_id)}, {"role": "assistant", "content": t[:60000]}]
        res = retry(lambda: self._memory(self.store).add(msgs, user_id=space, metadata={"task_id": task_id}))
        (self.store / "add_log.jsonl").open("a").write(json.dumps({"task_id": task_id, "result": res}, ensure_ascii=False, default=str) + "\n")

    def freeze(self):
        self._mem.clear()
        dst = self.frozen_dir()
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(self.store, dst)
