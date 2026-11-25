import argparse
import importlib
from pathlib import Path

ADAPTERS = {"mem0": "mem0", "zep": "zep"}

def load(name, state):
    if name not in ADAPTERS:
        raise SystemExit(f"unknown memory system: {name} (known: {', '.join(sorted(ADAPTERS))})")
    return importlib.import_module(f"fdabench2.memory.{ADAPTERS[name]}").Adapter(state)

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("op", choices=["retrieve", "mount", "write", "freeze"])
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--space")
    ap.add_argument("--task")
    ap.add_argument("--run-dir")
    ap.add_argument("--out")
    ap.add_argument("--audit")
    ap.add_argument("--frozen", action="store_true")
    a = ap.parse_args(argv)
    ad = load(a.adapter, Path(a.state))
    if a.op == "retrieve":
        Path(a.out).write_text(ad.retrieve(a.space, a.task, frozen=a.frozen, audit=a.audit) or "")
    elif a.op == "mount":
        ad.mount(Path(a.run_dir), frozen=a.frozen)
    elif a.op == "write":
        ad.write(Path(a.run_dir), a.space, a.task)
    else:
        ad.freeze()

if __name__ == "__main__":
    main()
