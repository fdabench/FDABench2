import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("FDABENCH2_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT))
from fdabench2 import experience as X
from fdabench2.config import RUNS
from fdabench2.tasks import revision

MEMORIES = ("M0", "M1", "M1L", "M3", "mem0", "zep")

def content_hash(state, mechanism):
    parts = {"M1": ["transcripts"], "M1L": ["transcripts"], "M3": ["notes_final.md", "annex_frozen"], "mem0": ["adapter_frozen"], "zep": ["adapter_frozen"]}.get(mechanism, [])
    h = hashlib.sha256()
    for part in parts:
        base = Path(state) / part
        files = [base] if base.is_file() else sorted(q for q in base.rglob("*") if q.is_file()) if base.is_dir() else []
        for f in files:
            h.update(str(f.relative_to(state)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:16]

class GatewayFailure(RuntimeError):
    pass

def label(harness):
    model = os.environ.get("MODEL")
    if not model:
        raise SystemExit("set MODEL (the model id passed to the harness)")
    return f"{model.split('/')[-1]}__{harness}"

def solve(harness, task_id, solve_dir, experience=None, duties=None, meta=None):
    solve_dir = Path(solve_dir)
    rec_file = solve_dir / "record.json"
    if rec_file.exists():
        try:
            old = json.loads(rec_file.read_text())
            if old.get("task_revision") == revision(task_id):
                return old
        except Exception:
            pass
        stale = solve_dir / "stale"
        stale.mkdir(exist_ok=True)
        rec_file.rename(stale / f"record.{int(os.path.getmtime(rec_file))}.json")
    solve_dir.mkdir(parents=True, exist_ok=True)
    cmd = ["bash", str(ROOT / "harnesses" / harness / "solve.sh"), task_id, str(solve_dir)]
    if experience is not None:
        (solve_dir / "experience.md").write_text(experience)
        cmd += ["--experience", str(solve_dir / "experience.md")]
    if duties:
        (solve_dir / "duties.md").write_text(duties)
        cmd += ["--duties", str(solve_dir / "duties.md")]
    if meta:
        cmd += ["--meta"] + [f"{k}={v}" for k, v in meta.items()]
    p = subprocess.run(cmd, cwd=ROOT, stdout=open(solve_dir / "attempt.out", "w"), stderr=open(solve_dir / "attempt.err", "w"))
    if p.returncode == 75:
        raise GatewayFailure(f"{task_id}: the model gateway refused the request; rerun to resume")
    if not rec_file.exists():
        raise RuntimeError(f"{task_id}: no record produced (see {solve_dir}/attempt.err)")
    return json.loads(rec_file.read_text())

def adapter(op, name, state, **kw):
    cmd = [sys.executable, "-m", "fdabench2.memory.cli", op, "--adapter", name, "--state", str(state)]
    for k, v in kw.items():
        if v is True:
            cmd.append(f"--{k}")
        elif v not in (None, False):
            cmd += [f"--{k}", str(v)]
    subprocess.run(cmd, cwd=ROOT, check=True)

class Memory:

    def __init__(self, mechanism, state, space, log_roots=()):
        if mechanism not in MEMORIES:
            raise ValueError(f"memory must be one of {MEMORIES}")
        self.m, self.state, self.space = mechanism, Path(state), space
        self.log_roots = [Path(r) for r in log_roots]
        for d in ("transcripts", "memory", "annex"):
            (self.state / d).mkdir(parents=True, exist_ok=True)
        (self.state / "memory" / "notes.md").touch()
        self.frozen = False

    def _notes(self):
        return self.state / ("notes_final.md" if self.frozen else "memory/notes.md")

    def _annex(self):
        return self.state / ("annex_frozen" if self.frozen else "annex")

    def experience(self, task_id, run_dir):
        if self.m == "M0":
            return ""
        if self.m == "M1":
            reports = [(f.name.split("__", 1)[-1][: -len(".last.md")], f.read_text(errors="replace")) for f in sorted((self.state / "transcripts").glob("*.last.md"))]
            return X.session_logs(reports)
        if self.m == "M1L":
            sessions = []
            for f in sorted((self.state / "transcripts").glob("*.last.md")):
                tid = f.name.split("__", 1)[-1][: -len(".last.md")]
                log = next((t for t in (X.session_log(r / tid) for r in self.log_roots) if t is not None), None)
                sessions.append((tid, log if log is not None else f.read_text(errors="replace"), log is not None))
            return X.session_logs_full(sessions)
        if self.m == "M3":
            run_dir = Path(run_dir)
            if (run_dir / "annex").exists():
                for q in [run_dir / "annex", *(run_dir / "annex").rglob("*")]:
                    q.chmod(q.stat().st_mode | 0o200)
                shutil.rmtree(run_dir / "annex")
            if self._annex().is_dir():
                shutil.copytree(self._annex(), run_dir / "annex")
                for q in sorted((run_dir / "annex").rglob("*"), reverse=True):
                    q.chmod(q.stat().st_mode & ~0o222)
                (run_dir / "annex").chmod((run_dir / "annex").stat().st_mode & ~0o222)
            return X.structured_memory(self._notes(), self._annex())
        out = Path(run_dir) / ".experience.md"
        Path(run_dir).mkdir(parents=True, exist_ok=True)
        adapter("retrieve", self.m, self.state, space=self.space, task=task_id, out=out, audit=Path(run_dir) / "memory_retrieval.json", frozen=self.frozen)
        adapter("mount", self.m, self.state, **{"run-dir": run_dir, "frozen": self.frozen})
        return out.read_text()

    def duties(self, run_dir, tools=False):
        if self.m != "M3":
            return None
        return X.TOOLS_DUTY if tools else X.NOTES_DUTY.format(run_dir=run_dir)

    def learn(self, task_id, run_dir):
        run_dir = Path(run_dir)
        if self.m == "M0":
            return
        if self.m in ("M1", "M1L"):
            if (run_dir / "last.md").exists():
                n = len(list((self.state / "transcripts").glob("*.last.md")))
                shutil.copy2(run_dir / "last.md", self.state / "transcripts" / f"{n:03d}__{task_id}.last.md")
        elif self.m == "M3":
            for base in (run_dir, run_dir / ".run"):
                if (base / "notes.md").is_file():
                    shutil.copy2(base / "notes.md", self.state / "memory" / "notes.md")
                if (base / "annex").is_dir():
                    shutil.rmtree(self.state / "annex", ignore_errors=True)
                    shutil.copytree(base / "annex", self.state / "annex")
        else:
            adapter("write", self.m, self.state, **{"run-dir": run_dir, "space": self.space, "task": task_id})

    def freeze(self):
        if self.m == "M3":
            shutil.copy2(self.state / "memory" / "notes.md", self.state / "notes_final.md")
            shutil.rmtree(self.state / "annex_frozen", ignore_errors=True)
            shutil.copytree(self.state / "annex", self.state / "annex_frozen")
        elif self.m in ("mem0", "zep"):
            adapter("freeze", self.m, self.state)
        self.frozen = True
        self.digest = content_hash(self.state, self.m)
        (self.state / "frozen.sha256").write_text(self.digest + "\n")

    def reset(self):
        for d in ("transcripts", "memory", "annex"):
            shutil.rmtree(self.state / d, ignore_errors=True)
            (self.state / d).mkdir(parents=True, exist_ok=True)
        (self.state / "memory" / "notes.md").touch()

def charge(run_dir, state, task_id, key, stage):
    usage = Path(state) / "adapter" / "usage.jsonl"
    cost = Path(run_dir) / "cost.json"
    if not usage.exists() or not cost.exists():
        return
    tok = 0
    for line in usage.read_text().splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("task_id") == task_id and r.get("stage") == stage:
            tok += (r.get("input_tokens") or 0) + (r.get("output_tokens") or 0)
    c = json.loads(cost.read_text())
    c.setdefault("ledger", {"solve": c.get("total_tokens"), "mine": 0, "manage": 0})[key] = tok
    cost.write_text(json.dumps(c, indent=1))


def run_event(harness, space, history, targets, memory, out_root, fact=None, meta=None, base=None, fork=None, log_roots=()):
    """fork: a finished run of the same history under another memory (M1L reuses the M1 history runs and reads their logs)."""
    out_root = Path(out_root)
    if fork is not None and (Path(fork) / ".state" / "history_done").exists() and not (out_root / ".state" / "history_done").exists():
        shutil.rmtree(out_root / ".state", ignore_errors=True)
        shutil.copytree(Path(fork) / ".state", out_root / ".state")
    mem = Memory(memory, out_root / ".state", space, log_roots=[out_root, *([fork] if fork is not None else []), *log_roots])
    if not (out_root / ".state" / "history_done").exists():
        mem.reset()
        if base is not None:
            shutil.copytree(base, out_root / ".state", dirs_exist_ok=True)
            (out_root / ".state" / "history_done").unlink(missing_ok=True)
        for tid in history:
            d = out_root / tid
            d.mkdir(parents=True, exist_ok=True)
            exp = mem.experience(tid, d)
            solve(harness, tid, d, experience=exp, duties=mem.duties(d), meta=dict(meta or {}, phase="history"))
            mem.learn(tid, d)
            if memory in ("mem0", "zep"):
                charge(d, mem.state, tid, "mine", "add")
        mem.freeze()
        (out_root / ".state" / "history_done").write_text("\n".join(history) + "\n")
    else:
        mem.frozen = True
        mem.digest = content_hash(mem.state, memory)
    for tid in targets:
        d = out_root / tid
        d.mkdir(parents=True, exist_ok=True)
        exp = mem.experience(tid, d)
        if fact:
            exp = X.with_fact(exp, fact)
        solve(harness, tid, d, experience=exp, duties=None, meta=dict(meta or {}, phase="target", experience_hash=mem.digest))
        if memory in ("mem0", "zep"):
            charge(d, mem.state, tid, "manage", "search")

def parallel(jobs, n):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=n) as ex:
        for f in [ex.submit(j) for j in jobs]:
            f.result()
