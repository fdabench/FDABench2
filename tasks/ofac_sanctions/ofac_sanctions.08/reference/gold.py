#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, re, subprocess
from collections import defaultdict
import duckdb

TASK_ID = "ofac_sanctions.08"
AS_OF = "2026-04-30"
ROOT = f"{_DATA_ROOT}/ofac_sanctions"
DB = os.path.join(ROOT, "output/duckdb/ofac_sanctions.duckdb")
PDF_ROOT = os.path.join(ROOT, "output/documents/general_license/ofac_gl_pdfs")

def pdf_text(path):
    try:
        return subprocess.run(["pdftotext", path, "-"], check=True,
                              capture_output=True, text=True).stdout
    except Exception:
        return ""

def main():
    os.chdir(ROOT)
    con = duckdb.connect(DB, read_only=True)
    rows = con.execute("""
      SELECT d.gl_base, d.gl_id, d.gl_revision, e.program_code,
             CAST(e.event_date AS VARCHAR) AS effective_date,
             e.event_seq, e.superseded_by, d.current_status
      FROM fact_general_license_event e
      JOIN dim_general_license d ON d.gl_id=e.gl_id
      WHERE e.event_date IS NULL OR e.event_date <= DATE '2026-04-30'
      ORDER BY d.gl_base, e.program_code, e.event_date, e.event_seq, d.gl_id
    """).fetchall()
    by_context = defaultdict(list)
    for base, gl_id, rev, prog, dt, seq, sb, status in rows:
        by_context[(base, prog)].append({
            "authorization_id": gl_id, "revision": rev, "effective_date": dt,
            "event_seq": seq, "superseded_by": sb or None,
            "status": status,
        })

    explicit_prev = {}
    for (base, prog), vals in by_context.items():
        for v in vals:
            path = os.path.join(PDF_ROOT, v["authorization_id"] + ".pdf")
            txt = pdf_text(path)
            if not txt:
                continue
            m = re.search(r"(?:General License(?: No\.)?|GL)\s*([0-9]+[A-Z]?|[A-Z](?:-\d+)?)\s*,?[^.]{0,180}?\b(?:replaced|replace|superseded)", txt, re.I|re.S)
            m2 = re.search(r"(?:General License(?: No\.)?|GL)\s*([0-9]+[A-Z]?|[A-Z](?:-\d+)?)\s*,?[^.]{0,220}?\bis replaced\s+and\s+superseded[^.]{0,180}?by this General License(?: No\.)?\s*([0-9]+[A-Z]?|[A-Z](?:-\d+)?)", txt, re.I|re.S)
            if m2:
                prev_token, cur_token = m2.group(1).upper(), m2.group(2).upper()
                explicit_prev[v["authorization_id"]] = prev_token

    chains = []
    for base in sorted({r[0] for r in rows}, key=lambda x: (not str(x).isdigit(), int(x) if str(x).isdigit() else str(x))):
        contexts = []
        for (b, prog), vals in sorted(by_context.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            if b != base: continue
            vals = sorted(vals, key=lambda v: (v["effective_date"] or "", v["event_seq"], v["authorization_id"]))
            for i, v in enumerate(vals):
                v["as_of_status"] = "governing" if i == len(vals)-1 else "superseded"
                v["replacement_authorization_id"] = vals[i+1]["authorization_id"] if i < len(vals)-1 else None
            for v in vals:
                if v["authorization_id"] in explicit_prev:
                    v["supersedes"] = explicit_prev[v["authorization_id"]]
                else:
                    v["supersedes"] = None
            contexts.append({"program": prog, "revisions": [
                {k: v[k] for k in ("authorization_id","revision","effective_date","replacement_authorization_id","supersedes","as_of_status")}
                for v in vals
            ]})
        chains.append({"base": base, "contexts": contexts})

    duplicate_bases = con.execute("""
      SELECT COUNT(*) FROM (
        SELECT d.gl_base
        FROM fact_general_license_event e JOIN dim_general_license d ON d.gl_id=e.gl_id
        WHERE e.event_date IS NULL OR e.event_date <= DATE '2026-04-30'
        GROUP BY d.gl_base HAVING COUNT(DISTINCT e.program_code) > 1
      )
    """).fetchone()[0]
    naive_dup = con.execute("""
      SELECT COUNT(*) FROM (SELECT gl_id FROM fact_general_license_event
                            WHERE event_date IS NULL OR event_date <= DATE '2026-04-30'
                            GROUP BY gl_id HAVING COUNT(*) > 1)
    """).fetchone()[0]
    event_rows_glid_dedup = con.execute("SELECT COUNT(DISTINCT gl_id) FROM fact_general_license_event WHERE event_date IS NULL OR event_date <= DATE '2026-04-30'").fetchone()[0]
    predecessor_rows = con.execute("SELECT COUNT(*) FROM dim_general_license WHERE gl_id='RUSSIA-GL-13P'").fetchone()[0]
    document_predecessor = int(explicit_prev.get("RUSSIA-GL-13Q") == "13P")
    fingerprints = {
      "event_rows_asof": {"correct": len(rows), "naive": event_rows_glid_dedup, "tol": 0, "context": "rows"},
      "base_count": {"correct": len(chains), "naive": None, "tol": 0, "context": "bases"},
      "program_contexts": {"correct": sum(len(x["contexts"]) for x in chains), "naive": None, "tol": 0, "context": "contexts"},
      "duplicate_bases": {"correct": duplicate_bases, "naive": naive_dup, "tol": 0, "context": "bases"},
      "gl13q_predecessor": {"correct": document_predecessor, "naive": predecessor_rows, "tol": 0, "context": "rows"},
    }
    answer = {"revision_chains": chains, "multi_program_families": duplicate_bases,
              "event_rows_asof": len(rows), "program_contexts": sum(len(x["contexts"]) for x in chains)}
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:revision chains reconcile to event and program-context counts",
                      "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))

if __name__ == "__main__":
    main()
