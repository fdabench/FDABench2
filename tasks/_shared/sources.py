"""Resolve a declared evidence source of a data space to its file.

Reference programs open every source file through `src()` so that a source can be swapped for an edited copy
(environment variable SOURCE_OVERRIDE, a JSON object {relative path: replacement file}) when checking that the
reference answer depends on it. Paths are relative to the data space's output/ directory under DATA_ROOT (default /data).
"""
import json
import os


def src(rel, space=None, scenario=None):
    override = os.environ.get('SOURCE_OVERRIDE')
    if override:
        m = json.loads(override)
        if rel in m:
            return m[rel]
    s = space or scenario or os.environ.get('DATA_SPACE')
    if not s:
        raise RuntimeError('set DATA_SPACE or pass space=')
    return os.path.join(os.environ.get('DATA_ROOT', '/data'), s, 'output', rel)
