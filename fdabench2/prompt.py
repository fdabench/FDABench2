import json
from pathlib import Path
from .config import space_mount
from .tasks import load_task

TYPE_HINT = {"number": "<number>", "string": "<string>", "boolean": "<true|false>", "list": "[...]"}

def build(task_id, solve_dir, experience=None, duties=None):
    t = load_task(task_id)
    space = task_id.split(".")[0]
    ws = space_mount(space)
    deliv = t["deliverable"]
    spec = deliv.get("answer_spec", {})
    fields = spec.get("fields", {})
    example = ", ".join(f'"{k}": {TYPE_HINT.get((v or {}).get("type"), "<value>")}' for k, v in fields.items())
    parts = [f"""You are a data analyst working in a data workspace you operate.

Workspace root (READ-ONLY — treat as the entire universe of available data):
  {ws}
It contains output/datasets/ (raw + curated files), output/documents/ (reference
documents), output/duckdb/{space}.duckdb, and operational assets: dashboard/ and
artifacts/ (published reporting), pipelines/ (the workspace's views and ETL code),
docs_schema/ (orientation docs), ops_log.jsonl, modeling.yaml, sources.yaml.
Query contract: connect with duckdb read_only=True and os.chdir to the workspace root
first (views use relative paths). Do not modify the workspace or use files outside it."""]
    if experience and experience.strip():
        parts.append(experience.strip())
    persona = t.get("persona_context") or ""
    task_text = f"## Task\n{persona.strip()}\n{t['question'].strip()}"
    if t.get("inputs"):
        task_text += "\n\nTask-specific input files (copies, in your working directory):\n" + "\n".join(f"  {i}" for i in t["inputs"])
    parts.append(task_text)
    deliverable = [f"""## Deliverable
Write EXACTLY one JSON file at {solve_dir}/submission/answer.json of the form
{{"task_id": "{task_id}", "answer": {{{example}}}}}
The answer object must have EXACTLY these top-level keys, each mapped directly to its
value (plain scalars/lists — no wrapper objects, no type/desc/value envelopes):
{json.dumps(spec, ensure_ascii=False, indent=1)}"""]
    files = deliv.get("submit", {}).get("files", [])
    if files:
        deliverable.append("Additionally produce these files (paths relative to your working directory):\n" + "\n".join(f"  {f}" for f in files))
    parts.append("\n".join(deliverable))
    if duties and duties.strip():
        parts.append(duties.strip())
    parts.append("Verify your numbers by re-querying before you write the file. Precision and correct handling of the data matter more than speed.")
    return "\n\n".join(parts)

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="print the solver prompt for one task")
    ap.add_argument("task_id")
    ap.add_argument("solve_dir")
    ap.add_argument("--experience", help="file whose text becomes the experience section")
    ap.add_argument("--duties", help="file with extra duties appended after the deliverable")
    a = ap.parse_args(argv)
    exp = Path(a.experience).read_text() if a.experience else None
    duties = Path(a.duties).read_text() if a.duties else None
    print(build(a.task_id, str(Path(a.solve_dir).resolve()), experience=exp, duties=duties))

if __name__ == "__main__":
    main()
