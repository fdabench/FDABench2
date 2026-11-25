import functools
import json
import os
from pathlib import Path

ROOT = Path(os.environ.get("FDABENCH2_ROOT", Path(__file__).resolve().parents[1]))
DATA_ROOT = Path(os.environ.get("DATA_ROOT", "/data"))
MOUNT = Path("/data")
TASKS = ROOT / "tasks"
WORKLOADS = ROOT / "workloads"
RUNS = Path(os.environ.get("FDABENCH2_RUNS", ROOT / "runs"))
PRIVATE = Path(os.environ["FDABENCH2_PRIVATE"]) if os.environ.get("FDABENCH2_PRIVATE") else None

@functools.lru_cache(maxsize=None)
def task_dir(task_id):
    d = TASKS / task_id.split(".")[0] / task_id
    if PRIVATE is not None and (PRIVATE / d.parent.name / task_id).is_dir() and (d / "grading.json").exists():
        if json.loads((d / "grading.json").read_text()).get("masked"):
            return PRIVATE / d.parent.name / task_id
    return d

def space_dir(space):
    return DATA_ROOT / space

def space_mount(space):
    return MOUNT / space
