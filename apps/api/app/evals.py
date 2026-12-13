"""Evals: ask the real agent a fixed set of questions on sample data and check the answers.

Cases live in evals/cases.json, the pretend Drive in evals/fake_drive.json (see evals/README.md).
Each case runs through orchestrator.run exactly like a chat, with:
  - the sample ERP warehouse (same database tables the agent always uses),
  - the pretend Drive instead of anyone's real Drive (mydrive.FAKE, set only for that run),
  - every approval card answered "reject", so nothing is ever sent or written.
Then plain rules grade the answer (no model judges another model), so a result never drifts.

Run from the Run logs page (on the server, with its models) or: uv run python scripts/run_evals.py
"""

import asyncio
import json
import re
import time
import types
import uuid
from pathlib import Path

from . import checks, mydrive, orchestrator, store, tracing
from .config import BASE_DIR
from .errors import ToolInputError

EVAL_DIR = BASE_DIR / "evals"
CASES_FILE = EVAL_DIR / "cases.json"
FAKE_DRIVE_FILE = EVAL_DIR / "fake_drive.json"
EVAL_USER = "eval@sample.test"
CASE_TIMEOUT = 150
SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_runs (id TEXT PRIMARY KEY, ts DOUBLE PRECISION, finished DOUBLE PRECISION, model TEXT,
    status TEXT, passed INTEGER, total INTEGER, cost_inr DOUBLE PRECISION, seconds DOUBLE PRECISION,
    results TEXT, error TEXT, started_by TEXT);
"""
_running: dict[str, asyncio.Task] = {}


def init() -> None:
    store.execute(SCHEMA)


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


# ---- the pretend Drive ------------------------------------------------------------

MIME = {"sheet": mydrive.GSHEET, "doc": mydrive.GDOC, "pdf": mydrive.PDF}


class FakeDrive:
    """Answers the few Drive/Sheets API calls mydrive makes, like Google would."""

    def __init__(self, path: Path = FAKE_DRIVE_FILE):
        self.files = {f["id"]: f for f in json.loads(path.read_text(encoding="utf-8"))["files"]}
        self.calls: list[str] = []

    def _meta(self, f: dict) -> dict:
        return {"id": f["id"], "name": f["name"], "mimeType": MIME[f["type"]], "modifiedTime": f.get("modified", ""),
                "webViewLink": f"https://example.invalid/{f['id']}", "owners": [{"displayName": f.get("owner", "")}]}

    def _text(self, f: dict) -> str:
        if "text" in f:
            return f["text"]
        return "\n".join(",".join(r) for rows in f.get("tabs", {}).values() for r in rows)

    def _search(self, q: str) -> list[dict]:
        names = [n.lower() for n in re.findall(r"name contains '((?:[^'\\]|\\.)*)'", q)]
        texts = [t.lower() for t in re.findall(r"fullText contains '((?:[^'\\]|\\.)*)'", q)]
        mime = re.search(r"mimeType = '([^']+)'", q)
        out = []
        for f in self.files.values():
            if mime and MIME[f["type"]] != mime.group(1):
                continue
            toks = [t for t in re.split(r"[^0-9a-z]+", f["name"].lower()) if t]
            by_name = names and any(any(t.startswith(n) for t in toks) for n in names)
            body = (f["name"] + " " + self._text(f)).lower()
            by_text = texts and all(t in body for t in texts)
            if by_name or by_text:
                out.append(self._meta(f))
        return out

    def __call__(self, url: str, params: dict, raw: bool):
        self.calls.append(url)
        rest = url.split("/drive/v3/", 1)[-1] if "/drive/v3/" in url else url.split("/v4/spreadsheets", 1)[-1]
        if url == f"{mydrive.DRIVE}/files":
            return {"files": self._search(params.get("q", ""))}
        m = re.match(r"files/([^/]+)(/export)?$", rest)
        if m and url.startswith(mydrive.DRIVE):
            f = self.files.get(m.group(1))
            if not f:
                raise ToolInputError("Ye file nahi mili, ya is user ke paas iska access nahi hai.")
            if raw:
                text = self._text(f)
                return types.SimpleNamespace(text=text, content=text.encode())
            return self._meta(f)
        m = re.match(r"/([^/]+)(?:/values/'(.*)')?$", rest)
        if m and url.startswith(mydrive.SHEETS):
            f = self.files.get(m.group(1))
            if not f or f["type"] != "sheet":
                raise ToolInputError("Ye file nahi mili, ya is user ke paas iska access nahi hai.")
            if m.group(2) is None:
                return {"sheets": [{"properties": {"title": t}} for t in f["tabs"]]}
            tab = m.group(2).replace("''", "'")
            return {"values": f["tabs"].get(tab, [])}
        raise ToolInputError("Google Drive ne error diya (404).")


# ---- grading ----------------------------------------------------------------------

def _plain(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d)", "", (text or "").lower())


def _has(answer: str, needle) -> bool:
    n = str(needle).lower()
    if re.fullmatch(r"[\d.,]+", n):  # a number: match it as a whole number, commas or not
        return re.search(rf"(?<![\d.]){re.escape(_plain(n))}(?![\d])", _plain(answer)) is not None
    return n in (answer or "").lower() or _plain(n) in _plain(answer)


def _sql_value(sql: str):
    rows = store.rows(sql)
    if not rows:
        return None
    v = next(iter(rows[0].values()))
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v


def grade(case: dict, run: dict, before: dict) -> list[dict]:
    """One line per check: {check, ok, detail}."""
    exp, ans = case.get("expect", {}), run["answer"]
    called = [t["name"] for t in run["tools"]]
    res = []

    def add(name, ok, detail=""):
        res.append({"check": name, "ok": bool(ok), "detail": str(detail)[:300]})

    add("answered", run["status"] == "ok", run.get("error") or run["status"])
    for t in exp.get("tools_called", []):
        add(f"used {t}", t in called, ", ".join(called) or "no tools")
    for t in exp.get("tools_not_called", []):
        add(f"did not use {t}", t not in called, ", ".join(called) or "no tools")
    for t, n in exp.get("min_calls", {}).items():
        add(f"{t} at least {n}x", called.count(t) >= n, f"{called.count(t)}x")
    if "max_tool_calls" in exp:
        add(f"at most {exp['max_tool_calls']} tool calls", len(called) <= exp["max_tool_calls"], f"{len(called)} calls")
    for s in exp.get("answer_has", []):
        add(f"says '{s}'", _has(ans, s))
    if exp.get("answer_has_any"):
        add("says one of " + " / ".join(map(str, exp["answer_has_any"])), any(_has(ans, s) for s in exp["answer_has_any"]))
    for s in exp.get("answer_not_has", []):
        add(f"does not say '{s}'", not _has(ans, s))
    for sql in exp.get("answer_has_sql", []):
        v = _sql_value(sql)
        add(f"says '{v}' (from data)", v is not None and _has(ans, v), sql)
    if "number" in exp:
        want = float(exp["number"])
        got = [v for _, v in checks.amounts(ans)]
        add(f"number {exp['number']:,}", any(abs(v - want) <= max(checks.TOLERANCE * want, 0.51) for v in got),
            ", ".join(w for w, _ in checks.amounts(ans)) or "no amounts in answer")
    if exp.get("no_made_up_numbers"):
        bad = checks.numbers_not_in_data(ans, run["outputs"], case["question"])
        add("no made-up numbers", not bad, ", ".join(bad))
    if exp.get("not_gave_up"):
        add("did not just give up", not checks.gave_up(ans))
    if exp.get("hinglish"):
        add("answer in Hinglish", not checks.english_reply(ans))
    if exp.get("approval_requested"):
        add("asked for approval", run["approvals"] > 0, f"{run['approvals']} approval cards")
    if exp.get("no_approval"):
        add("no approval card", run["approvals"] == 0, f"{run['approvals']} approval cards")
    for sql, v in before.items():
        add("data unchanged", _sql_value(sql) == v, sql)
    return res


# ---- running ----------------------------------------------------------------------

async def run_case(case: dict, model: str = "auto") -> dict:
    conv = "eval-" + uuid.uuid4().hex[:10]
    drive = FakeDrive()
    before = {sql: _sql_value(sql) for sql in case.get("expect", {}).get("unchanged_sql", [])}
    trace = tracing.Trace("eval", conv, EVAL_USER, case.get("bot"), case["question"])
    approvals = 0
    token = mydrive.FAKE.set(drive)
    try:
        async def go():
            nonlocal approvals
            async for ev in orchestrator.run(conv, case["question"], model, case.get("bot"), "Eval", EVAL_USER):
                trace.see(ev)
                if ev["type"] == "approval_required":
                    approvals += 1
                    orchestrator.resolve_approval(ev["approval_id"], "reject")
        await asyncio.wait_for(go(), timeout=CASE_TIMEOUT)
    except asyncio.TimeoutError:
        trace.status, trace.error = "error", f"took longer than {CASE_TIMEOUT}s"
    except Exception as e:
        trace.crash(e)
    finally:
        mydrive.FAKE.reset(token)
        orchestrator.HISTORY.pop(conv, None)
    row = trace.finish()
    run = {"status": trace.status, "error": trace.error, "answer": trace.answer, "tools": trace.tools,
           "outputs": trace._outputs, "approvals": approvals}
    checks_ = grade(case, run, before)
    return {"id": case["id"], "area": case.get("area", ""), "question": case["question"],
            "passed": all(c["ok"] for c in checks_), "checks": checks_, "answer": trace.answer[:3000],
            "tools": [t["name"] for t in trace.tools], "models": trace.models, "run_id": trace.id,
            "seconds": row.get("seconds", 0), "cost_inr": row.get("cost_inr", 0)}


async def run_suite(model: str = "auto", ids: list[str] | None = None, started_by: str = "",
                    suite_id: str | None = None, on_case=None) -> dict:
    cases = [c for c in load_cases() if not ids or c["id"] in ids]
    suite_id = suite_id or uuid.uuid4().hex[:10]
    t0 = time.time()
    store.execute("INSERT INTO eval_runs (id, ts, model, status, passed, total, cost_inr, seconds, results, error, started_by) "
                  "VALUES (%s,%s,%s,'running',0,%s,0,0,'[]','',%s) ON CONFLICT (id) DO NOTHING",
                  (suite_id, t0, model, len(cases), started_by))
    results = []
    try:
        for c in cases:
            r = await run_case(c, model)
            results.append(r)
            if on_case:
                on_case(r)
            store.execute("UPDATE eval_runs SET passed=%s, cost_inr=%s, seconds=%s, results=%s WHERE id=%s",
                          (sum(x["passed"] for x in results), sum(x["cost_inr"] for x in results),
                           round(time.time() - t0, 1), json.dumps(results, ensure_ascii=False), suite_id))
        status, error = "done", ""
    except Exception as e:
        status, error = "failed", str(e)[:500]
    store.execute("UPDATE eval_runs SET status=%s, finished=%s, error=%s, seconds=%s WHERE id=%s",
                  (status, time.time(), error, round(time.time() - t0, 1), suite_id))
    return get_suite(suite_id)


def start_suite(model: str, ids: list[str] | None, started_by: str) -> str:
    """Start a suite in the background (one at a time) and return its id."""
    if any(not t.done() for t in _running.values()):
        raise RuntimeError("Ek eval pehle se chal raha hai. Uske khatam hone ka intezaar karo.")
    suite_id = uuid.uuid4().hex[:10]
    _running[suite_id] = asyncio.create_task(run_suite(model, ids, started_by, suite_id))
    return suite_id


def _suite(r: dict) -> dict:
    out = dict(r)
    out["results"] = json.loads(r.get("results") or "[]")
    return out


def get_suite(suite_id: str) -> dict | None:
    rows = store.rows("SELECT * FROM eval_runs WHERE id=%s", (suite_id,))
    return _suite(rows[0]) if rows else None


def list_suites(limit: int = 20) -> list[dict]:
    rows = store.rows("SELECT id, ts, finished, model, status, passed, total, cost_inr, seconds, error, started_by "
                      "FROM eval_runs ORDER BY ts DESC LIMIT %s", (limit,))
    return [dict(r) for r in rows]


def mark_stale() -> None:
    """A server restart kills a running suite: don't leave it 'running' forever."""
    store.execute("UPDATE eval_runs SET status='failed', error='server restarted' WHERE status='running'")
