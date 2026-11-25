from __future__ import annotations

import argparse
import importlib
import sys
import time
import traceback

from ._common import logger, append_bootstrap_log

ORDER = [
    "fetch_scotus_cfpb_v_cfsa",
    "fetch_cfpb_complaints",
    "fetch_ecfr_12cfr",
    "fetch_cfpb_rules_fr",
    "fetch_cfpb_supervisory_highlights",
    "fetch_cfpb_advisory_opinions",
    "fetch_cfpb_enforcement",
    "fetch_ny_dfs_actions",
    "fetch_fed_enforcement",
    "fetch_occ_enforcement",
    "fetch_fdic_enforcement",
    "fetch_credit_card_court_filings",
    "fetch_fdic_consumer_compliance_manual",
    "fetch_fdic_qbp",
]


def main(only: list[str] | None = None, skip: list[str] | None = None) -> int:
    only = set(only or [])
    skip = set(skip or [])
    failures: list[str] = []
    start = time.monotonic()
    for name in ORDER:
        if only and name not in only:
            continue
        if name in skip:
            continue
        modpath = f"archive.DataScenarios.us_retail_banking_supervision.scripts.{name}"
        logger.info("=" * 70)
        logger.info("BOOTSTRAP component %s START", name)
        t0 = time.monotonic()
        try:
            mod = importlib.import_module(modpath)
            rc = mod.run()
            elapsed = time.monotonic() - t0
            logger.info("BOOTSTRAP component %s done in %.1fs rc=%d", name, elapsed, rc)
            if rc != 0:
                failures.append(name)
        except Exception as e:
            elapsed = time.monotonic() - t0
            logger.error("BOOTSTRAP component %s CRASHED in %.1fs: %s", name, elapsed, e)
            logger.error(traceback.format_exc())
            failures.append(name)
            append_bootstrap_log(name, "crash", error=str(e))
    total = time.monotonic() - start
    logger.info("=" * 70)
    logger.info("BOOTSTRAP complete in %.1f min. failures=%s", total / 60.0, failures)
    return 0 if not failures else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--only", nargs="*")
    p.add_argument("--skip", nargs="*")
    args = p.parse_args()
    sys.exit(main(only=args.only, skip=args.skip))
