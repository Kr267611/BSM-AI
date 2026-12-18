"""Run the evals from a terminal, against your local database and the models in your .env.

    cd apps/api
    uv run python scripts/run_evals.py                      # all cases, model chosen by the router
    uv run python scripts/run_evals.py --model llama-3.3-70b-versatile --only drive-total,drive-find-typo
    uv run python scripts/run_evals.py --min-pass 0.8       # exit code 1 if fewer than 80% pass

Every case calls a real model, so it costs money (or free-tier quota). Sample data only.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import access, db, departments, evals, rag, seed, store, tracing  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Run BSM AI evals")
    ap.add_argument("--model", default="auto", help="model id from the Models page, or auto")
    ap.add_argument("--only", default="", help="comma separated case ids")
    ap.add_argument("--min-pass", type=float, default=0.0, help="fail (exit 1) below this pass rate, 0..1")
    args = ap.parse_args()

    seed.build()
    store.init()
    tracing.init()
    evals.init()
    rag.init()
    departments.init()
    access.init()
    db.setup_sql_logins()
    departments.refresh_grants()

    ids = [i.strip() for i in args.only.split(",") if i.strip()] or None

    def show(r: dict) -> None:
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"{mark}  {r['id']:<32} {r['seconds']:>5.1f}s  Rs {r['cost_inr']:.2f}  {', '.join(r['models'])}", flush=True)
        for c in r["checks"]:
            if not c["ok"]:
                print(f"        x {c['check']}  {c['detail']}", flush=True)

    suite = asyncio.run(evals.run_suite(args.model, ids, "terminal", on_case=show))
    db.close()
    rate = suite["passed"] / suite["total"] if suite["total"] else 0
    print(f"\n{suite['passed']}/{suite['total']} passed ({rate:.0%}), Rs {suite['cost_inr']:.2f}, {suite['seconds']}s "
          f"[eval run {suite['id']}]")
    return 1 if rate < args.min_pass or suite["status"] != "done" else 0


if __name__ == "__main__":
    sys.exit(main())
