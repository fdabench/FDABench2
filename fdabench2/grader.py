import hashlib
import json
import subprocess
import sys
from pathlib import Path

def _resolve(answer, path):
    cur = answer
    for part in str(path).split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            if part not in cur:
                raise KeyError(f"missing field {path!r} (at {part!r})")
            cur = cur[part]
        else:
            raise KeyError(f"cannot descend into {type(cur).__name__} at {part!r}")
    return cur

def _num(x):
    if isinstance(x, bool):
        raise ValueError("bool is not numeric")
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        return float(x.replace(",", "").strip())
    raise ValueError(f"not numeric: {x!r}")

class _Row(tuple):

    def __new__(cls, values, keys):
        obj = super().__new__(cls, values)
        obj.keys = tuple(str(k).strip().lower() for k in keys)
        return obj

    def keyed(self):
        return dict(zip(self.keys, self))

    def __eq__(self, other):
        if tuple.__eq__(self, other) is True:
            return True
        if isinstance(other, _Row):
            a, b = self.keyed(), other.keyed()
            return a.keys() == b.keys() and all(a[k] == b[k] for k in a)
        return False

    def __ne__(self, other):
        return not self.__eq__(other)

    __hash__ = tuple.__hash__

_WS = None
def _norm(x, ci=False):
    global _WS
    if _WS is None:
        import re as _re; _WS = _re.compile(r"[\s_\-]+")
    if isinstance(x, str):
        x = x.strip()
        try:
            n = float(x.replace(",", ""))
            if x and x.replace(",", "").replace(".", "", 1).replace("-", "", 1).replace("+", "", 1).isdigit():
                return int(n) if n == int(n) else n
        except ValueError:
            pass
        return _WS.sub(" ", x.lower())
    if isinstance(x, float) and x == int(x):
        return int(x)
    if isinstance(x, list):
        return [_norm(v, ci) for v in x]
    if isinstance(x, dict):
        return _Row(tuple(_norm(v, ci) for v in x.values()), list(x.keys()))
    return x

def _norm_list(xs, ci=False):
    if not isinstance(xs, list):
        raise ValueError(f"expected list, got {type(xs).__name__}")
    return [_norm(v, ci) for v in xs]

def _key(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False)

VOCAB = ("numeric_tolerance", "field_equals", "field_nonempty", "list_exact", "set_equals", "contains_all",
         "artifact_check", "exec_suite", "findings_match", "claims_check")
CTX_CHECKS = ("artifact_check", "exec_suite", "findings_match", "claims_check")

def normalize(chk):
    ALIASES = {"exact": "field_equals", "json_equals": "field_equals", "json_exact": "field_equals", "equals": "field_equals",
               "exact_match": "field_equals", "string_exact": "field_equals",
               "nonempty": "field_nonempty", "string_nonempty": "field_nonempty", "field_present": "field_nonempty"}
    if chk.get("check") in ALIASES:
        return {**chk, "check": ALIASES[chk["check"]]}
    if "check" in chk:
        return chk
    for alias in ("type", "op", "kind"):
        if chk.get(alias) in VOCAB:
            out = dict(chk)
            out["check"] = out.pop(alias)
            return out
    for k in VOCAB:
        if k in chk and isinstance(chk[k], dict):
            return {"check": k, **chk[k]}
    return chk

def _p(ctx, key, rel):
    import os
    base = Path(ctx[key])
    p = (base / rel) if not Path(rel).is_absolute() else Path(rel)
    base_n = os.path.normpath(str(base.absolute()))
    p_n = os.path.normpath(str(p.absolute()))
    if not (p_n == base_n or p_n.startswith(base_n + os.sep)):
        raise ValueError(f"path {rel!r} escapes {key}")
    if not p.exists() and not Path(rel).is_absolute():
        stripped = str(rel)
        if stripped.startswith(base.name + "/"):
            alt = base / stripped[len(base.name) + 1:]
            if alt.exists():
                return alt
    return p

def _artifact_rel(con, path, fmt):
    src = f"read_parquet('{path}')" if fmt == "parquet" else \
          f"read_csv_auto('{path}', header=true)"
    con.execute(f"CREATE OR REPLACE VIEW artifact AS SELECT * FROM {src}")

_TYPE_COARSE = {"number": {"BIGINT", "INTEGER", "DOUBLE", "FLOAT", "HUGEINT", "DECIMAL", "SMALLINT", "TINYINT"},
                "string": {"VARCHAR"}, "bool": {"BOOLEAN"},
                "date": {"DATE", "TIMESTAMP", "TIMESTAMP WITH TIME ZONE"}}

def _artifact_check(chk, ctx):
    import duckdb
    path = _p(ctx, "solve_dir", chk["path"])
    if not path.exists():
        return False, f"artifact missing: {chk['path']}"
    con = duckdb.connect()
    _artifact_rel(con, str(path), chk.get("format", "csv"))
    cols = con.execute("DESCRIBE artifact").fetchall()
    names = [c[0] for c in cols]
    types = {c[0]: c[1].upper() for c in cols}
    if "schema" in chk:
        want = list(chk["schema"].keys())
        if names != want:
            return False, f"columns: got {names} expected {want}"
        for c, t in chk["schema"].items():
            if t in _TYPE_COARSE and not any(types[c].startswith(x) for x in _TYPE_COARSE[t]):
                return False, f"column {c}: type {types[c]} not {t}"
    if "row_count" in chk:
        n = con.execute("SELECT count(*) FROM artifact").fetchone()[0]
        if n != chk["row_count"]:
            return False, f"row_count: got {n} expected {chk['row_count']}"
    if "canonical_sha256" in chk:
        keys = chk.get("key_cols") or names[:1]
        rnd = int(chk.get("float_round", 6))
        order = ", ".join(f'"{k}"' for k in keys)
        sel = ", ".join(
            f'round("{c}", {rnd})' if any(types[c].startswith(t) for t in ("DOUBLE", "FLOAT", "DECIMAL"))
            else f'"{c}"' for c in names)
        h = hashlib.sha256()
        for row in con.execute(f"SELECT {sel} FROM artifact ORDER BY {order}").fetchall():
            h.update(("\x1f".join("" if v is None else str(v) for v in row) + "\n").encode())
        got = h.hexdigest()
        if got != chk["canonical_sha256"]:
            return False, f"canonical_sha256: got {got[:16]}… expected {chk['canonical_sha256'][:16]}…"
    for pr in chk.get("cell_probes", []):
        where = " AND ".join(f'"{k}" = ?' for k in pr["key"])
        rows = con.execute(f'SELECT "{pr["column"]}" FROM artifact WHERE {where}',
                           list(pr["key"].values())).fetchall()
        if len(rows) != 1:
            return False, f"cell_probe {pr['key']}: {len(rows)} rows matched"
        got = rows[0][0]
        try:
            ok = abs(_num(got) - _num(pr["expected"])) <= float(pr.get("atol", 0)) + \
                 float(pr.get("rtol", 0)) * abs(_num(pr["expected"]))
        except (ValueError, TypeError):
            ok = _norm(got) == _norm(pr["expected"])
        if not ok:
            return False, f"cell_probe {pr['key']}.{pr['column']}: got {got!r} expected {pr['expected']!r}"
    for pr in chk.get("aggregate_probes", []):
        got = con.execute(pr["sql"]).fetchone()[0]
        ok = abs(_num(got) - _num(pr["expected"])) <= float(pr.get("atol", 0)) + \
             float(pr.get("rtol", 0)) * abs(_num(pr["expected"]))
        if not ok:
            return False, f"aggregate_probe: got {got} expected {pr['expected']} ({pr['sql'][:60]})"
    return True, "artifact ok"

_EXEC_RUNNER = r"""
import json, os, sys
spec = json.load(open(sys.argv[1]))
os.chdir(spec["workspace"])
import duckdb
out = []
if spec["kind"] == "sql_views":
    con = duckdb.connect()
    con.execute(open(spec["entry"]).read())
    for c in spec["cases"]:
        try:
            out.append({"id": c["id"], "got": con.execute(c["query"]).fetchone()[0]})
        except Exception as e:
            out.append({"id": c["id"], "error": str(e)[:300]})
else:
    import importlib.util
    m = importlib.util.spec_from_file_location("submitted_metric", spec["entry"])
    mod = importlib.util.module_from_spec(m); m.loader.exec_module(mod)
    con = duckdb.connect(spec["duckdb"], read_only=True) if spec.get("duckdb") else duckdb.connect()
    for c in spec["cases"]:
        try:
            out.append({"id": c["id"], "got": mod.metric(con, **c["call"])})
        except Exception as e:
            out.append({"id": c["id"], "error": str(e)[:300]})
print(json.dumps(out, default=str))
"""

def _exec_suite(chk, ctx):
    entry = _p(ctx, "solve_dir", chk["entry"])
    if not entry.exists():
        return False, f"entry missing: {chk['entry']}"
    data_root = json.dumps(str(Path(ctx["workspace"]).parent))[1:-1]
    suite = json.loads(_p(ctx, "reference_dir", chk["suite"]).read_text().replace("${DATA_ROOT}", data_root))
    cases = suite["cases"] if isinstance(suite, dict) else suite
    spec = {"kind": chk.get("kind", "sql_views"), "entry": str(entry),
            "workspace": str(ctx["workspace"]), "cases": cases,
            "duckdb": (suite.get("duckdb") if isinstance(suite, dict) else None)}
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(spec, f)
        spec_path = f.name
    try:
        r = subprocess.run([sys.executable, "-c", _EXEC_RUNNER, spec_path],
                           capture_output=True, text=True, timeout=int(chk.get("timeout_s", 300)))
    except subprocess.TimeoutExpired:
        return False, "exec_suite: timeout"
    finally:
        Path(spec_path).unlink(missing_ok=True)
    if r.returncode != 0:
        return False, f"exec_suite: runner failed: {r.stderr[-300:]}"
    got = {g["id"]: g for g in json.loads(r.stdout)}
    passed, details = 0, []
    for c in cases:
        g = got.get(c["id"], {})
        if "error" in g or "got" not in g:
            details.append(f"{c['id']}: {g.get('error', 'no result')}")
            continue
        try:
            ok = abs(_num(g["got"]) - _num(c["expected"])) <= float(c.get("atol", 0)) + \
                 float(c.get("rtol", 1e-9)) * abs(_num(c["expected"]))
        except (ValueError, TypeError):
            ok = _norm(g["got"]) == _norm(c["expected"])
        if ok:
            passed += 1
        else:
            details.append(f"{c['id']}: got {g['got']!r} expected {c['expected']!r}")
    frac = passed / max(1, len(cases))
    ok = frac >= float(chk.get("min_pass", 1.0))
    return ok, f"suite {passed}/{len(cases)} passed" + ("" if ok else f"; fails: {details[:4]}")

def _findings_match(chk, ctx, answer):
    got = _resolve(answer, chk["field"])
    if not isinstance(got, list):
        return False, f"{chk['field']}: expected list"
    gold = json.loads(_p(ctx, "reference_dir", chk["gold"]).read_text())
    keys = chk["match_on"]
    mf, mrtol = chk.get("magnitude_field"), float(chk.get("magnitude_rtol", 0.05))

    def sig(item):
        return tuple(str(item.get(k, "")).strip().lower() for k in keys)

    def mag_ok(a, g):
        if not mf or mf not in g:
            return True
        try:
            return abs(_num(a.get(mf)) - _num(g[mf])) <= mrtol * abs(_num(g[mf]))
        except (ValueError, TypeError):
            return False

    gold_hit, ans_hit = set(), set()
    for gi, g in enumerate(gold):
        for ai, a in enumerate(got):
            if isinstance(a, dict) and sig(a) == sig(g) and mag_ok(a, g):
                gold_hit.add(gi)
                ans_hit.add(ai)
                break
    recall = len(gold_hit) / max(1, len(gold))
    precision = len(ans_hit) / max(1, len(got))
    ok = recall >= float(chk.get("min_recall", 0.8)) and precision >= float(chk.get("min_precision", 0.8))
    return ok, f"findings recall={recall:.2f} precision={precision:.2f} (gold {len(gold)}, got {len(got)})"

def _claims_check(chk, ctx, answer):
    claims = _resolve(answer, chk["claims_field"])
    if not isinstance(claims, list):
        return False, f"{chk['claims_field']}: expected list"
    by_id = {str(c.get("id")): c for c in claims if isinstance(c, dict)}
    for sub in chk.get("checks", []):
        cid = str(sub["id"])
        if cid not in by_id:
            return False, f"claim {cid!r} missing"
        ok, msg = check_one({"value": by_id[cid].get("value")},
                            {**{k: v for k, v in sub.items() if k != "id"}, "field": "value"})
        if not ok:
            return False, f"claim {cid}: {msg}"
    if chk.get("require_evidence_paths", False):
        for cid, c in by_id.items():
            paths = c.get("evidence_path") or c.get("evidence_paths") or []
            if isinstance(paths, str):
                paths = [paths]
            if not paths or not any(_p(ctx, "workspace", p).exists() for p in paths):
                return False, f"claim {cid}: no resolvable evidence path"
    return True, f"{len(by_id)} claims ok"

def detect_traps(answer, traps):
    answer = normalize_answer(answer)
    hits = []
    for tr in traps or []:
        det = tr.get("detect", {})
        if tr.get("detect_mode", "answer") != "answer":
            continue
        try:
            got = _resolve(answer, det["field"])
            if abs(_num(got) - _num(det["value"])) <= float(det.get("atol", 0)):
                hits.append(tr["trap_id"])
        except Exception:
            try:
                if _norm(_resolve(answer, det["field"])) == _norm(det["value"]):
                    hits.append(tr["trap_id"])
            except Exception:
                pass
    return hits

def check_one(answer, chk, ctx=None):
    chk = normalize(chk)
    t = chk["check"]
    if t in CTX_CHECKS:
        if ctx is None:
            raise ValueError(f"{t} requires ctx (solve_dir/reference_dir/workspace)")
        if t == "artifact_check":
            return _artifact_check(chk, ctx)
        if t == "exec_suite":
            return _exec_suite(chk, ctx)
        if t == "findings_match":
            return _findings_match(chk, ctx, normalize_answer(answer))
        if t == "claims_check":
            return _claims_check(chk, ctx, normalize_answer(answer))
    field = chk.get("field")
    ci = bool(chk.get("case_insensitive", False))
    if t == "numeric_tolerance":
        got = _num(_resolve(answer, field))
        exp = _num(chk["expected"])
        atol = float(chk.get("atol", 0.0))
        rtol = float(chk.get("rtol", 0.0))
        ok = abs(got - exp) <= atol + rtol * abs(exp)
        return ok, f"{field}: got {got} expected {exp} (atol={atol}, rtol={rtol})"
    if t == "field_equals":
        got = _norm(_resolve(answer, field), ci)
        exp = _norm(chk["expected"], ci)
        return got == exp, f"{field}: got {got!r} expected {exp!r}"
    if t == "field_nonempty":
        got = _resolve(answer, field)
        ok = got is not None and got != "" and got != [] and got != {}
        return ok, f"{field}: got {got!r} expected a non-empty value"
    if t == "list_exact":
        got = _norm_list(_resolve(answer, field), ci)
        exp = _norm_list(chk["expected"], ci)
        natol = float(chk.get("numeric_atol", 0.0))
        if natol > 0:
            def eq(a, b):
                ka, kb = getattr(a, 'keys', None), getattr(b, 'keys', None)
                if ka and kb and set(ka) == set(kb):
                    da, db = dict(zip(ka, a)), dict(zip(kb, b))
                    return all(eq(da[k], db[k]) for k in ka)
                if isinstance(a, tuple) and isinstance(b, tuple) and len(a) == len(b):
                    return all(eq(x, y) for x, y in zip(a, b))
                try:
                    return abs(_num(a) - _num(b)) <= natol + 1e-9
                except (ValueError, TypeError):
                    return a == b
            ok = len(got) == len(exp) and all(eq(a, b) for a, b in zip(got, exp))
            return ok, f"{field}: tolerant compare (atol={natol}) {'ok' if ok else 'mismatch'}"
        return got == exp, f"{field}: got {got!r} expected {exp!r}"
    if t == "set_equals":
        got = sorted(map(_key, _norm_list(_resolve(answer, field), ci)))
        exp = sorted(map(_key, _norm_list(chk["expected"], ci)))
        return got == exp, f"{field}: got {got!r} expected {exp!r}"
    if t == "contains_all":
        got = set(map(_key, _norm_list(_resolve(answer, field), ci)))
        exp = [_key(v) for v in _norm_list(chk["expected"], ci)]
        missing = [e for e in exp if e not in got]
        return not missing, f"{field}: missing {missing!r}"
    raise ValueError(f"unknown check type {t!r}")

def normalize_answer(ans):
    if isinstance(ans, dict) and set(ans.keys()) == {"fields"} and isinstance(ans["fields"], dict):
        ans = ans["fields"]
    if isinstance(ans, dict) and ans and all(
        isinstance(v, dict) and "value" in v for v in ans.values()
    ):
        ans = {k: v["value"] for k, v in ans.items()}
    return ans

def grade(answer, checks, ctx=None):
    answer = normalize_answer(answer)
    failures = []
    for i, chk in enumerate(checks):
        try:
            ok, msg = check_one(answer, chk, ctx)
        except Exception as e:
            ok, msg = False, f"error: {e}"
        if not ok:
            failures.append({"index": i, "check": normalize(chk).get("check"), "detail": msg})
    return {"pass": not failures, "n_checks": len(checks), "failures": failures}

def score_task(answer, grading, ctx=None):
    g = grade(answer, grading.get("det", []), ctx)
    trap_hits = detect_traps(answer, grading.get("traps", []))
    rubric = grading.get("rubric")
    det_w = float(grading.get("score", {}).get("det_weight", 1.0 if not rubric else 0.7))
    return {"det_pass": g["pass"], "det_failures": g["failures"], "trap_hits": trap_hits,
            "needs_rubric": bool(rubric) and g["pass"],
            "det_weight": det_w,
            "score_det_only": det_w if g["pass"] else 0.0}

if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        ans = json.load(f)
    with open(sys.argv[2]) as f:
        cks = json.load(f)
    print(json.dumps(grade(ans, cks), ensure_ascii=False, indent=2))
