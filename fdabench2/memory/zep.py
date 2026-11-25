import asyncio
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from .base import MemoryAdapter, llm_settings, retry
from ..tasks import question

class Adapter(MemoryAdapter):
    name = "zep"

    def __init__(self, state):
        super().__init__(state)
        self.k = int(os.environ.get("MEMORY_TOPK", "10"))

    def _graph(self, root, gid):
        from graphiti_core import Graphiti
        from graphiti_core.driver.kuzu_driver import KuzuDriver
        from graphiti_core.llm_client.config import LLMConfig
        from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient
        from graphiti_core.embedder.openai import OpenAIEmbedder, OpenAIEmbedderConfig
        from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient
        s = llm_settings()
        cfg = LLMConfig(api_key=s["api_key"], model=s["model"], small_model=s["model"], temperature=0.0, base_url=s["base_url"])
        llm = OpenAIGenericClient(config=cfg, structured_output_mode="json_object")
        orig = llm.generate_response

        async def generate(*a, **k):
            r = await orig(*a, **k)
            if isinstance(r, dict) and set(r.keys()) <= {"properties", "required", "type", "title"} and isinstance(r.get("properties"), dict):
                r = r["properties"]
            return r
        llm.generate_response = generate
        self._wrap_usage(llm)
        emb = OpenAIEmbedder(config=OpenAIEmbedderConfig(embedding_model=s["embed_model"], embedding_dim=1536, api_key=s["embed_api_key"], base_url=s["embed_base_url"]))
        root.mkdir(parents=True, exist_ok=True)
        driver = KuzuDriver(db=str(root / "graph.kuzu"))
        driver._database = gid
        self._ensure_fts(driver)
        return Graphiti(graph_driver=driver, llm_client=llm, embedder=emb, cross_encoder=OpenAIRerankerClient(config=cfg))

    @staticmethod
    def _ensure_fts(driver):
        import kuzu
        from graphiti_core.driver.driver import GraphProvider
        from graphiti_core.graph_queries import get_fulltext_indices
        conn = kuzu.Connection(driver.db)
        for q in ["INSTALL FTS;", "LOAD EXTENSION FTS;"] + get_fulltext_indices(GraphProvider.KUZU):
            try:
                conn.execute(q)
            except Exception:
                pass
        conn.close()

    def _wrap_usage(self, llm):
        comp = getattr(getattr(getattr(llm, "client", None), "chat", None), "completions", None)
        if comp is None or getattr(comp, "_wrapped", False):
            return
        orig, adapter = comp.create, self

        async def create(*a, **kw):
            r = await orig(*a, **kw)
            u = getattr(r, "usage", None)
            adapter.log_usage(stage=adapter._stage, task_id=adapter._task, model=kw.get("model"), input_tokens=getattr(u, "prompt_tokens", None), output_tokens=getattr(u, "completion_tokens", None))
            return r
        comp.create = create
        comp._wrapped = True

    @staticmethod
    def _gid(space):
        return re.sub(r"[^A-Za-z0-9_-]", "_", space)

    def write(self, run_dir, space, task_id):
        self._stage, self._task = "add", task_id
        q = question(task_id)
        t = self.work_log(Path(run_dir))
        if not t:
            return

        async def go():
            from graphiti_core.nodes import EpisodeType
            g = self._graph(self.store, self._gid(space))
            try:
                await g.build_indices_and_constraints()
                r = await g.add_episode(name=task_id, episode_body=f"Request: {q}\n\nAnalyst report:\n{t[:20000]}", source=EpisodeType.text,
                                        source_description="analyst work report", reference_time=datetime.now(timezone.utc), group_id=self._gid(space))
                return {"nodes": len(getattr(r, "nodes", []) or []), "edges": len(getattr(r, "edges", []) or [])}
            finally:
                await g.close()
        res = retry(lambda: asyncio.run(go()))
        (self.store / "add_log.jsonl").open("a").write(json.dumps({"task_id": task_id, "result": res}, ensure_ascii=False) + "\n")

    def retrieve(self, space, task_id, frozen=False, audit=None):
        root = self.active_dir(frozen)
        self._stage, self._task = "search", task_id
        q = question(task_id)
        if not (root / "graph.kuzu").exists():
            self.write_audit(audit, {"task_id": task_id, "query": q, "retrieved": []})
            return ""

        async def go():
            g = self._graph(root, self._gid(space))
            try:
                return await g.search(q, group_ids=[self._gid(space)], num_results=self.k)
            finally:
                await g.close()
        try:
            edges = asyncio.run(go())
        except Exception as e:
            self.write_audit(audit, {"task_id": task_id, "query": q, "error": repr(e), "retrieved": []})
            return ""
        day = lambda d: d.strftime("%Y-%m-%d") if d else None
        items = [{"fact": e.fact, "valid_at": day(getattr(e, "valid_at", None)), "invalid_at": day(getattr(e, "invalid_at", None))} for e in edges if getattr(e, "fact", "")]
        self.write_audit(audit, {"task_id": task_id, "query": q, "k": self.k, "retrieved": items})
        if not items:
            return ""

        def line(i):
            s = f"- {i['fact']}"
            if i["valid_at"]:
                s += f" (valid from {i['valid_at']}"
            if i["invalid_at"]:
                s += f"{', ' if i['valid_at'] else ' ('}no longer valid since {i['invalid_at']}"
            return s + (")" if i["valid_at"] or i["invalid_at"] else "")
        return "## Facts from your prior work in this workspace (Zep)\n" + "\n".join(line(i) for i in items)
