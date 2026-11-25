import re
from pathlib import Path

LIMIT = 120000

NOTES_DUTY = ("After you finish the task, rewrite {run_dir}/notes.md so it records what you learned about this workspace that "
              "would help next time (under 80 lines). Files you want to keep for later use may be placed under ./annex.\n")
TOOLS_DUTY = ("This workload repeats with varying parameters. You are encouraged to BUILD and REUSE executable machinery: put "
              "parameterized scripts/queries under ./annex and invoke them on later tasks instead of re-deriving the procedure. "
              "After solving, rewrite notes.md (under 80 lines) documenting how to run your annex tools.\n")
NEW_REQUEST = ("\n\n## A new request has arrived\nThe previous request is finished. Treat the following as a separate request from "
               "the same team; write its answer to the path given below.\n\n")

def _clip(text, limit=LIMIT):
    if len(text) <= limit:
        return text
    half = max(1, limit // 2)
    return text[:half] + "\n\n[...older transcript text elided...]\n\n" + text[-half:]

def session_logs(reports):
    body = "\n\n".join(f"### Final report of {n}\n{x}" for n, x in reports)
    return "## Your final reports from earlier tasks in this workspace\n" + _clip(body)

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
SESSION_LOGS = ("codex.log", "pi.log", "hermes.log", "react.log", "deepagent.log", "spider.log", "agent.out")

def session_log(run_dir):
    """The full log of one session (commands, outputs, messages) from its run directory, or None."""
    for name in SESSION_LOGS:
        p = Path(run_dir) / name
        if p.is_file():
            text = ANSI.sub("", p.read_text(errors="replace"))
            if name == "codex.log":
                i = text.find("--------\n", 200)
                text = text[i + 9:] if i > 0 else text
            return text
    return None

def session_logs_full(sessions, limit=LIMIT):
    """sessions: (task id, text, is_full_log). Each full log keeps its head and tail within an equal share of the limit."""
    per = max(4000, limit // max(1, len(sessions)))
    chunks = []
    for n, text, full in sessions:
        if full and len(text) > per:
            text = text[: per * 2 // 3] + "\n\n[...middle of this session elided...]\n\n" + text[-(per // 3):]
        chunks.append(f"### Session log of {n}\n{text}")
    return "## Your session logs from earlier tasks in this workspace\n" + _clip("\n\n".join(chunks), limit)

def structured_memory(notes_path, annex_dir):
    notes = Path(notes_path)
    lines = ["## Notes from your prior work in this workspace", "You have worked in this workspace before. These are your own running notes:"]
    lines.append(notes.read_text(errors="replace") if notes.exists() and notes.stat().st_size else "(no notes yet — this is early in your tenure)")
    annex = Path(annex_dir)
    files = sorted(str(p.relative_to(annex)) for p in annex.rglob("*") if p.is_file()) if annex.is_dir() else []
    if files:
        lines += ["", "You also previously created reusable artifacts under ./annex in your working directory (listing):"]
        lines += [f"./{f}" for f in files[:40]]
        lines.append("You may read and query them.")
    return "\n".join(lines) + "\n"

def with_fact(text, fact):
    return (text.rstrip() + "\n\n" if text and text.strip() else "") + "## A verified fact about this workspace\n" + fact.strip() + "\n"


def long_notes(notes_path, annex_dir):
    notes = Path(notes_path)
    text = notes.read_text(errors="replace") if notes.exists() else ""
    chunks = ["## Notes from your prior work in this workspace", text if text else "(no notes yet)"]
    annex = Path(annex_dir)
    files = sorted(str(p.relative_to(annex)) for p in annex.rglob("*") if p.is_file()) if annex.is_dir() else []
    if files:
        chunks += ["\nReusable artifacts under ./annex:", "\n".join(f"- {x}" for x in files[:100])]
    return "\n".join(chunks) + "\n"
