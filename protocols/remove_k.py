import json
import random
import re
import time
import urllib.request
from pathlib import Path

TEXT = (".md", ".txt", ".sql", ".py", ".json", ".yaml", ".yml")
FIND = """A data agent kept the memory below while working in a data workspace. We test whether one specific piece of knowledge, K, is what helps it later. Find the lines that carry K so they can be removed and everything else kept.

K: {k}

A line carries K if it states K, paraphrases it, implies it, or applies it (a filter, join, code line or note that only makes sense because of K, or a number that is correct only because K was taken into account). Lines about other facts, paths, tables, columns or procedures do NOT carry K, even if they mention the same table or column.
Return STRICT JSON: {{"delete": [line numbers], "why": "<=30 words"}}; an empty list if no line carries K.

Memory, numbered:
{lines}"""
CHECK = """Below is a data agent's memory and a statement K. Could a careful analyst reading ONLY this memory know or infer K (not just guess it from general knowledge)? Answer STRICT JSON: {{"derivable": true|false, "evidence": "the memory text that gives it away, or empty"}}.

K: {k}

Memory:
{mem}"""

def call(base, key, model, text):
    body = {"model": model, "messages": [{"role": "user", "content": text}], "response_format": {"type": "json_object"}}
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    err = None
    for a in range(5):
        try:
            return json.loads(json.load(urllib.request.urlopen(req, timeout=240))["choices"][0]["message"]["content"])
        except Exception as e:
            err = e
            time.sleep(5 + 10 * a)
    raise RuntimeError(f"remove_k: model call failed: {repr(err)[:200]}")

def donor_lines(knowledge, donor_notes, seed):
    names = {w.split(".")[-1].lower() for w in re.findall(r"[A-Za-z]\w*_\w+(?:\.\w+)?", knowledge)}
    out = []
    for f in donor_notes:
        for line in Path(f).read_text(errors="replace").splitlines():
            s = line.strip()
            if s.startswith("- ") and len(s) > 30 and not any(n in s.lower() for n in names):
                out.append(line)
    random.Random(seed).shuffle(out)
    return out

def remove_k(event_id, knowledge, state, donor_notes, base, key, find_model, check_model, passes=3):
    state = Path(state)
    donors, used = donor_lines(knowledge, donor_notes, event_id), set()

    def filler(n_chars):
        out, tot = [], 0
        for line in donors:
            if tot >= n_chars * 0.9:
                break
            if line in used:
                continue
            out.append(line)
            used.add(line)
            tot += len(line) + 1
        return out
    log = {"event": event_id, "knowledge": knowledge, "files": []}
    files = [state / "notes_final.md"] + ([p for p in sorted((state / "annex_frozen").rglob("*")) if p.is_file() and p.stat().st_size < 400_000 and p.suffix in TEXT] if (state / "annex_frozen").is_dir() else [])
    for f in files:
        if not f.exists():
            continue
        orig = text = f.read_text(errors="replace")
        removed, added, checks = [], [], []
        for _ in range(passes):
            lines = text.splitlines()
            r = call(base, key, find_model, FIND.format(k=knowledge, lines="\n".join(f"{i + 1}: {l}" for i, l in enumerate(lines))[:60000]))
            drop = {int(x) for x in r.get("delete", []) if str(x).isdigit() and 1 <= int(x) <= len(lines)}
            gone = [lines[i - 1] for i in sorted(drop)]
            fill = filler(sum(len(l) + 1 for l in gone)) if gone else []
            removed += gone
            added += fill
            text = "\n".join([l for i, l in enumerate(lines) if i + 1 not in drop] + fill) + "\n"
            checks.append(call(base, key, check_model, CHECK.format(k=knowledge, mem=text[:60000])))
            if not checks[-1].get("derivable"):
                break
        f.write_text(text)
        log["files"].append({"file": str(f.relative_to(state)), "removed": removed, "filler": added, "chars_before": len(orig), "chars_after": len(text),
                             "passes": len(checks), "k_still_derivable": bool(checks and checks[-1].get("derivable")), "check_evidence": checks[-1].get("evidence") if checks else ""})
    (state / "remove_k.json").write_text(json.dumps(log, indent=1, ensure_ascii=False))
    return log
