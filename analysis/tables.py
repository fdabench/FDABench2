import argparse
import json
import os
from pathlib import Path

ROOT = Path(os.environ.get("FDABENCH2_ROOT", Path(__file__).resolve().parents[1]))
NUMBERS = ROOT / "results" / "numbers.json"

def f(x, nd=2):
    return "--" if x is None else (f"{x:.{nd}f}" if isinstance(x, (int, float)) else str(x))

def main_rows(N, tier):
    for label, d in sorted(N.items()):
        L = d[tier]
        c, u, r = L["chains"], L["understanding"].get("M3", {}), L["revision"].get("B2", {})
        acc_exp = None if None in (c['3']['acc'], u.get('use'), r.get('new')) else (c['3']['acc'] + u['use'] + r['new']) / 3
        yield f"{label} & {f(c['1']['acc'])} & {f(c['3']['acc'])} & {f(c['3']['tool_ratio'])} & {f(u.get('cold'))} & {f(u.get('use'))} & {f(u.get('lg'))} & {f(u.get('gap'))} & {f(r.get('new'))} & {f(r.get('recur'))} & {f(r.get('retain'))} & {f(r.get('joint'))} & {f(acc_exp)} & {f(L['reference_cost'].get('usd_per_solve'))} \\\\"

def memory_rows(N, label):
    L = N[label]["full"]
    u, r, cells = L["understanding"], L["revision"], L["understanding_cells"]
    b0 = r.get("B0", {})
    yield f"No (C0) or old (B0) experience & {f(cells.get('C0.M0', {}).get('acc'))} & / & / & / & {f(cells.get('C0.M0', {}).get('usd_per_solve'))} & {f(b0.get('new'))} & {f(b0.get('recur'))} & {f(b0.get('retain'))} & {f(b0.get('usd_per_solve'))} & 0 \\\\"
    yield f"Unrelated experience (C1) & {f(cells.get('C1.M1', {}).get('acc'))} & 0.00 & 0.00 & / & {f(cells.get('C1.M1', {}).get('usd_per_solve'))} & / & / & / & / & {cells.get('C1.M1', {}).get('exp_tokens', '--')} \\\\"
    for name, key, branch in (("Session logs", "M1", "B1"), ("Structured memory", "M3", "B2"), ("Structured memory, knowledge K removed", "M3noK", None), ("Session logs, full log", "M1L", "M1L"), ("Mem0", "mem0", "mem0"), ("Zep", "zep", "zep")):
        m, b = u.get(key), r.get(branch, {})
        if m is None:
            continue
        rev = f"{f(b.get('new'))} & {f(b.get('recur'))} & {f(b.get('retain'))} & {f(b.get('usd_per_solve'))}" if branch else "/ & / & / & /"
        yield f"{name} & {f(m.get('use'))} & {f(m.get('lg'))} & {f(m.get('gap'))} & {f(m.get('neg'))} & {f(m.get('usd_per_solve'))} & {rev} & {m.get('exp_tokens', '--')} \\\\"
    m1, b3 = u.get("M1", {}), r.get("B3", {})
    c3_lg = None if None in (m1.get('oracle'), m1.get('unrelated')) else m1['oracle'] - m1['unrelated']
    yield f"Oracle (C3 / B3) & {f(m1.get('oracle'))} & {f(c3_lg)} & 1.00 & {f(L.get('understanding_oracle_neg'))} & {f(cells.get('C3.M1', {}).get('usd_per_solve'))} & {f(b3.get('new'))} & {f(b3.get('recur'))} & {f(b3.get('retain'))} & {f(b3.get('usd_per_solve'))} & {cells.get('C3.M1', {}).get('exp_tokens', '--')} \\\\"

def harness_rows(N, tier):
    for label, d in sorted(N.items()):
        L = d[tier]
        c, u, r, c0 = L["chains"], L["understanding"].get("M3", {}), L["revision"].get("B2", {}), L["understanding_cells"].get("C0.M0", {})
        model, harness = label.split("__", 1)
        yield f"{model} & {harness} & {f(u.get('cold'))} & {f(c['3']['tool_ratio'])} & {f(u.get('lg'))} & {f(u.get('gap'))} & {f(r.get('recur'))} & {f((c0.get('ctx0') or 0) / 1000, 1)} & {f(c0.get('usd'), 3)} & {f(c0.get('usd_per_solve'), 3)} \\\\"

def long_rows(N, label):
    L = N[label]["full"]["long"]
    names = {"reset": "No memory", "stateful": "Notes", "systemized": "Notes + programs", "systemized_noannex": "Notes, programs removed", "toolprompt": "Asked to build programs, no memory"}
    for arm, name in names.items():
        a = L.get(arm)
        if a:
            built = "n/a" if a.get("builds_tools") is None else f"{a['builds_tools']}/{a['sequences']}"
            yield f"{name} & {f(a['heldout_acc'])} & {f(a['observed_acc'])} & {f(a['tools'], 0)} & {f(a['usd'])} & {f(a['usd_per_solve'])} & {built} \\\\"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("table", choices=["main", "memory", "harness", "long"])
    ap.add_argument("--tier", default="lite")
    ap.add_argument("--label")
    ap.add_argument("--numbers", default=str(NUMBERS))
    a = ap.parse_args()
    N = json.load(open(a.numbers))
    rows = {"main": lambda: main_rows(N, a.tier), "memory": lambda: memory_rows(N, a.label), "harness": lambda: harness_rows(N, a.tier), "long": lambda: long_rows(N, a.label)}[a.table]()
    print("\n".join(rows))

if __name__ == "__main__":
    main()
