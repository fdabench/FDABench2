import argparse
import collections
import json
import os
import statistics as S
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
BLACK, DARK, MID, LIGHT, PALE, NAVY = "#1F1F1F", "#555555", "#8C8C8C", "#C4C4C4", "#E8E8E8", "#2F5F8A"
COND = ["#EAF0F6", "#B7C9DB", "#5B85B0", "#1E3F63"]
ARMS = [("reset", "Fresh start"), ("stateful", "Persistent notes"), ("systemized", "Systemized routine"), ("systemized_noannex", "Routine, no annex"), ("toolprompt", "Tool prompt only")]
ARM_STYLE = {"reset": dict(color=MID, ls=":", marker="o"), "stateful": dict(color=DARK, ls="--", marker="s"), "systemized": dict(color=NAVY, ls="-", marker="o"),
             "systemized_noannex": dict(color=LIGHT, ls="-", marker="^"), "toolprompt": dict(color=BLACK, ls="-.", marker="x")}
ARM_FILL = {"reset": PALE, "stateful": LIGHT, "systemized": NAVY, "systemized_noannex": MID, "toolprompt": DARK}
plt.rcParams.update({"font.family": "serif", "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8.5, "axes.labelweight": "bold", "legend.fontsize": 7,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.grid.axis": "y", "grid.alpha": 0.25, "legend.frameon": False, "pdf.fonttype": 42, "axes.axisbelow": True})

def fig_pareto(N, harness):
    rows = []
    for label, d in N.items():
        if not label.endswith("__" + harness):
            continue
        L = d["lite"]
        c0, c2, u = L["understanding_cells"].get("C0.M0"), L["understanding_cells"].get("C2.M3"), L["understanding"].get("M3")
        if c0 and c2 and u and c0.get("usd") and c2.get("usd"):
            rows.append((label.split("__")[0], u["cold"], u["use"], c0["usd"], c2["usd"]))
    rows.sort(key=lambda r: r[2])
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 0.22 * len(rows) + 0.6), gridspec_kw={"width_ratios": [1.15, 1]}, sharey=True)
    ys = list(range(len(rows)))
    for ax, i0, i1, log in ((axes[0], 1, 2, False), (axes[1], 3, 4, True)):
        for y, r in zip(ys, rows):
            x0, x1 = r[i0], r[i1]
            better = (x1 >= x0) if not log else (x1 <= x0)
            ax.plot([x0, x1], [y, y], color=NAVY if better else MID, lw=1.6, alpha=0.55, zorder=2, solid_capstyle="round")
            ax.scatter([x0], [y], facecolors="white", edgecolors=DARK, s=26, lw=1.0, zorder=3)
            ax.scatter([x1], [y], color=NAVY if better else "white", edgecolors=NAVY, s=30, lw=1.2, zorder=4, marker="o" if better else "D")
        ax.grid(True, axis="x")
        ax.grid(False, axis="y")
        if log:
            ax.set_xscale("log")
    axes[0].set_yticks(ys)
    axes[0].set_yticklabels([r[0] for r in rows], fontsize=7)
    axes[0].set_xlabel("Accuracy on understanding tests")
    axes[0].set_title("(a) Accuracy", fontweight="bold")
    axes[1].set_xlabel("Cost per query (USD, log)")
    axes[1].set_title("(b) Cost per query", fontweight="bold")
    key = [Line2D([], [], marker="o", ls="", mfc="white", mec=DARK, ms=5, label="Cold start"), Line2D([], [], marker="o", ls="", color=NAVY, ms=5, label="With experience"),
           Line2D([], [], marker="D", ls="", mfc="white", mec=NAVY, ms=4.5, label="With experience, worse")]
    fig.legend(handles=key, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.01), fontsize=6.8)
    fig.tight_layout(pad=0.3, w_pad=0.8, rect=(0, 0.06, 1, 1))
    fig.savefig(HERE / "fig_pareto.pdf")
    plt.close(fig)

def fig_revision(N, ref):
    r3 = N[ref]["full"]["revision"]
    fig, ax = plt.subplots(figsize=(2.45, 1.75))
    br = [("B0", "Cold start"), ("B1", "Session\nlogs"), ("B2", "Structured\nmemory"), ("B3", "Rule\ngiven")]
    mets = [("new", "Accuracy, new period", dict(color="#1E3F63")), ("retain", "Accuracy, old period kept", dict(color="#5B85B0")), ("recur", "Outdated value repeated", dict(color="#EAF0F6", hatch="////"))]
    w = 0.25
    for j, (m, lab, st) in enumerate(mets):
        vals = [(r3.get(b) or {}).get(m) for b, _ in br]
        xs = [i + (j - 1) * w for i in range(len(br))]
        ax.bar(xs, [v or 0 for v in vals], w, edgecolor="#3A4A5C", lw=0.4, label=lab, **st)
        for x, v in zip(xs, vals):
            if v is not None:
                ax.text(x, v + 0.01, f"{v:.2f}", ha="center", va="bottom", fontsize=5.8)
    ax.set_xticks(range(len(br)))
    ax.set_xticklabels([l for _, l in br], fontsize=7)
    ax.set_ylim(0, 1.45)
    ax.set_ylabel("Rate")
    ax.legend(loc="upper left", handlelength=1.1, fontsize=5.6, borderaxespad=0.1)
    fig.tight_layout(pad=0.3)
    fig.savefig(HERE / "fig_revision.pdf")
    plt.close(fig)

def fig_amortization(N, ref, db):
    import sqlite3
    con = sqlite3.connect(db)
    rows = [dict(zip(("unit", "arm", "position", "usd"), r)) for r in con.execute("select unit, arm, position, usd from runs where regime='long' and label=? and fresh=1 and seed=1", (ref,))]
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.2), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    for arm, lab in ARMS:
        by = collections.defaultdict(list)
        for r in rows:
            if r["arm"] == arm and r["usd"] is not None and r["position"] and r["position"] <= 9:
                by[int(r["position"])].append(r["usd"])
        if not by:
            continue
        pos, cum, tot = sorted(by), [], 0.0
        for p in pos:
            tot += S.mean(by[p])
            cum.append(tot)
        ax.plot(pos, cum, ms=3.2, lw=1.4, label=lab, **ARM_STYLE[arm])
    ax.axvspan(6.5, 9.5, color="0.94", zorder=0)
    ax.set_xlabel("Request in the sequence")
    ax.set_ylabel("Cumulative cost (USD)")
    ax.set_xticks(range(1, 10))
    ax.set_title("(a) Cumulative cost", fontweight="bold")
    ax.legend(loc="upper left", handlelength=2.2)
    ax = axes[1]
    lg = N[ref]["full"]["long"]
    arms = [a for a, _ in ARMS if a in lg]
    vals = [lg[a]["tools"] for a in arms]
    ax.bar(range(len(arms)), vals, 0.6, color=[ARM_FILL[a] for a in arms], edgecolor=DARK, lw=0.5)
    for i, v in enumerate(vals):
        ax.text(i, v + 0.2, f"{v:.0f}", ha="center", va="bottom", fontsize=6.5)
    ax.set_xticks(range(len(arms)))
    ax.set_xticklabels([dict(ARMS)[a].replace(" ", "\n", 1) for a in arms], fontsize=6.5)
    ax.set_ylabel("Tool calls per request")
    ax.set_title("(b) Tool calls", fontweight="bold")
    fig.tight_layout(pad=0.4, w_pad=1.2)
    fig.savefig(HERE / "fig_amortization.pdf")
    plt.close(fig)

CLASSES = [("stale_rule", "Rule applied outside its scope"), ("not_applied", "Known rule not used"), ("substitution", "Value copied from an earlier task"),
           ("scope", "Wrong population or filter"), ("delivery", "Format or rounding"), ("execution", "Stopped before answering")]

def fig_errors(errors_file):
    d = json.load(open(errors_file))
    groups = [("Understanding tests", lambda v: v["regime"] == "understanding", LIGHT), ("Revision tests", lambda v: v["regime"] == "revision", NAVY), ("Reuse chains", lambda v: v["regime"] == "chain", BLACK)]
    counts = {c: [sum(1 for v in d.values() if f(v) and v.get("class") == c) for _, f, _ in groups] for c, _ in CLASSES}
    order = sorted(CLASSES, key=lambda cl: -sum(counts[cl[0]]))
    n = len(d)
    fig, ax = plt.subplots(figsize=(3.3, 1.9))
    left = [0] * len(order)
    for gi, (glab, _, col) in enumerate(groups):
        vals = [counts[c][gi] for c, _ in order]
        ax.barh(range(len(order)), vals, 0.62, left=left, color=col, edgecolor=DARK, lw=0.4, label=glab)
        left = [l + v for l, v in zip(left, vals)]
    for i, _ in enumerate(order):
        ax.text(left[i] + 1.5, i, f"{left[i]}  ({100 * left[i] / n:.0f}%)", va="center", ha="left", fontsize=6.3, color=DARK)
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([lab for _, lab in order], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0, max(left) * 1.35)
    ax.set_xlabel(f"Failed runs ({n} in all)")
    ax.grid(axis="x", alpha=0.25)
    ax.grid(axis="y", alpha=0)
    ax.legend(loc="lower right", fontsize=6.3, handlelength=1.0)
    fig.tight_layout(pad=0.3)
    fig.savefig(HERE / "fig_errors.pdf")
    plt.close(fig)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--numbers", default=str(HERE.parent / "results" / "numbers.json"))
    ap.add_argument("--db", default=str(HERE.parent / "results" / "runs.sqlite"))
    ap.add_argument("--errors", default=str(HERE.parent / "results" / "errors.json"))
    ap.add_argument("--reference", help="label of the reference configuration, e.g. gpt-5.6-sol__codex")
    ap.add_argument("--harness", default="codex")
    a = ap.parse_args()
    N = json.load(open(a.numbers))
    ref = a.reference or next(iter(N))
    fig_pareto(N, a.harness)
    if N[ref]["full"]["revision"]:
        fig_revision(N, ref)
    if N[ref]["full"]["long"] and os.path.exists(a.db):
        fig_amortization(N, ref, a.db)
    if os.path.exists(a.errors):
        fig_errors(a.errors)
    print("wrote figures to", HERE)

if __name__ == "__main__":
    main()
