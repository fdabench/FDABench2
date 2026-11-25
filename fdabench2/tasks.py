import functools
import hashlib
import json
from .config import task_dir, WORKLOADS

def load_task(task_id):
    return json.loads((task_dir(task_id) / "task.json").read_text())

def load_grading(task_id):
    return json.loads((task_dir(task_id) / "grading.json").read_text())

def question(task_id):
    return load_task(task_id).get("question", "")

def _digest(paths):
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(str(p.name).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


@functools.lru_cache(maxsize=None)
def revision_record(task_id):
    d = task_dir(task_id)
    parts = {"public": _digest([d / "task.json"]), "grading": _digest([d / "grading.json"]),
             "reference": _digest([p for p in (d / "reference").rglob("*") if p.is_file() and "__pycache__" not in p.parts] if (d / "reference").is_dir() else []),
             "attachments": _digest([p for p in (d / "inbox").rglob("*") if p.is_file() and "__pycache__" not in p.parts] if (d / "inbox").is_dir() else [])}
    parts["task_revision"] = hashlib.sha256("".join(parts[k] for k in ("public", "grading", "reference", "attachments")).encode()).hexdigest()[:16]
    return parts


def is_masked(task_id):
    return bool(load_grading(task_id).get("masked"))


def revision(task_id):
    if is_masked(task_id):
        return json.loads((task_dir(task_id) / "revision.json").read_text())["task_revision"]
    return revision_record(task_id)["task_revision"]


def workload(name):
    return json.loads((WORKLOADS / f"{name}.json").read_text())

def manifest():
    return workload("manifest")

def chains():
    return workload("chains")

def understanding_events():
    return workload("understanding_events")

def revision_events():
    return workload("revision_events")

def long_sequences():
    return workload("long_sequences")

def lite():
    return workload("lite")

def prices():
    return {k: v for k, v in workload("prices").items() if not k.startswith("_")}
