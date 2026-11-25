import glob
import json
import re
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
STATUS = re.compile(r"\s*(succeeded|exited|failed|timed out|aborted)\b")
SQL = re.compile(r"duckdb|\bSELECT\b|\.execute\(|read_parquet|read_csv", re.I)
CODE = re.compile(r"run_python|\bpython3?\b|\.py\b|\bRscript\b|\bnode\b")
READ = re.compile(r"^\s*(cat|head|tail|sed -n|less|more|jq|pdftotext)\b|open\(|read_file|read_text\(|pd\.read_(csv|excel|json)", re.M)


def codex_commands(d):
    out = []
    for lg in sorted(Path(d).glob("codex*.log")):
        lines = ANSI.sub("", lg.read_text(errors="replace")).split("\n")
        i = 0
        while i < len(lines):
            if lines[i].strip() == "exec":
                j, cmd = i + 1, []
                while j < len(lines) and not STATUS.match(lines[j]) and lines[j].strip() not in ("exec", "codex", "thinking"):
                    cmd.append(lines[j])
                    j += 1
                out.append("\n".join(cmd))
                i = j
            i += 1
    return out


def pi_commands(d):
    out = []
    for f in glob.glob(str(Path(d) / ".pi_sessions" / "**" / "*.jsonl"), recursive=True):
        for line in open(f, errors="ignore"):
            try:
                m = json.loads(line).get("message") or {}
            except Exception:
                continue
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "toolCall":
                    a = c.get("arguments") or {}
                    out.append(f"{c.get('name')} " + (a.get("command") or a.get("path") or json.dumps(a) if isinstance(a, dict) else str(a)))
    return out


def loop_commands(d, name):
    p = Path(d) / name
    if not p.exists():
        return []
    return [m.group(1) for m in re.finditer(r"^\[\d+\] (.*)$", p.read_text(errors="replace"), re.M)]


def spider_commands(d):
    p = Path(d) / "spider.log"
    return [m.group(1) for m in re.finditer(r"^Action: (.*)$", p.read_text(errors="replace"), re.M)] if p.exists() else []


def hermes_commands(d):
    out = []
    for f in glob.glob(str(Path(d) / "hermes_state" / "sessions" / "*.json")):
        try:
            msgs = json.load(open(f)).get("messages") or []
        except Exception:
            continue
        for m in msgs:
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                out.append(f"{fn.get('name')} {fn.get('arguments', '')}")
    return out


def commands(d, harness):
    return {"codex": codex_commands, "pi": pi_commands, "hermes": hermes_commands, "spider": spider_commands,
            "react": lambda x: loop_commands(x, "react.log"), "deepagent": lambda x: loop_commands(x, "deepagent.log")}[harness](d)


def counters(cmds):
    return {"sql_queries": sum(1 for c in cmds if SQL.search(c)), "code_runs": sum(1 for c in cmds if CODE.search(c)),
            "files_opened": sum(1 for c in cmds if READ.search(c))}
