"""Demo provider: no API key needed.

It plays the part of the model with a fixed script per kind of question,
calling the same real tools (SQL on the sample warehouse, docs search,
WhatsApp with approval) so the whole UI and agent flow can be tested free.
"""

import asyncio
import json
import re
import uuid

from .base import LLMResult, ToolCall, ToolSpec, Usage, content_text

PO_ROUTE_SQL = """SELECT
  CASE
    WHEN l.quotation_no IS NOT NULL THEN 'Quotation comparison'
    WHEN l.indent_no IS NOT NULL OR l.rate_list_id IS NOT NULL THEN 'Approved rate-list'
    ELSE 'Direct PO'
  END AS route,
  COUNT(*) AS lines,
  ROUND(SUM(l.value) / 100000.0, 2) AS value_lakh
FROM po_lines l
GROUP BY route
ORDER BY lines DESC"""

PENDING_SQL = """SELECT doer, hod,
  COUNT(*) AS pending_tasks,
  MAX(CURRENT_DATE - planned_date) AS max_days_late
FROM fms_tasks
WHERE actual_date IS NULL AND planned_date < CURRENT_DATE
GROUP BY doer, hod
ORDER BY pending_tasks DESC"""

OUTSTANDING_SQL = """SELECT p.name AS party, p.city, p.salesman,
  COUNT(*) AS invoices,
  ROUND(SUM(i.amount - i.paid) / 100000.0, 2) AS outstanding_lakh,
  MAX(CURRENT_DATE - i.due_date) AS max_days_overdue
FROM invoices i JOIN parties p ON p.party_id = i.customer_id
WHERE i.amount > i.paid AND CURRENT_DATE - i.due_date > 90
GROUP BY p.party_id, p.name, p.city, p.salesman
ORDER BY outstanding_lakh DESC
LIMIT 15"""


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _sheet_pending_sql(system: str) -> str | None:
    """If a synced FMS sheet table (with planned/actual/doer columns) is listed in the prompt, query it."""
    for table, cols in re.findall(r"^- (sheet_\w+) <- .*?Columns: (.*)$", system, re.M):
        names = set(re.findall(r"(\w+) (?:DATE|TIMESTAMP|TEXT|NUMERIC|BOOLEAN|INTEGER) \[", cols))
        if {"planned", "actual", "doer"} <= names:
            hod = "hod" if "hod" in names else "'' AS hod"
            group = "doer, hod" if "hod" in names else "doer"
            return (f"SELECT doer, {hod},\n  COUNT(*) AS pending_tasks,\n  MAX(CURRENT_DATE - planned::date) AS max_days_late\n"
                    f"FROM {table}\nWHERE actual IS NULL AND planned < CURRENT_DATE\nGROUP BY {group}\n"
                    "ORDER BY pending_tasks DESC")
    return None


def _plan(question: str, system: str = "", tool_names: set[str] = frozenset()) -> tuple[str, list[tuple[str, dict, str]]]:
    w = _words(question)
    wants_send = bool(w & {"whatsapp", "reminder", "bhejo", "send", "remind"})
    if w & {"drive", "folder", "files", "file"} and "gdrive__drive_list" in tool_names:
        return "drive", [("gdrive__drive_list", {}, "Google Drive ke shared folder ki files dekhta hoon.")]
    if w & {"policy", "sop", "niyam", "rule", "rules", "contract", "document", "terms", "dispatch"}:
        return "docs", [("docs_search", {"query": question}, "Company documents mein dhoondhta hoon.")]
    if w & {"po", "purchase", "quotation", "pricing", "route", "routes", "indent"}:
        return "po", [
            ("sql_list_tables", {}, "Pehle dekhta hoon warehouse mein kaunsi tables hain."),
            ("sql_describe", {"table": "po_lines"}, "PO lines ki columns dekhta hoon: quotation, indent, rate-list link."),
            ("sql_query", {"sql": PO_ROUTE_SQL}, "Ab har PO line ko teen routes mein baant ke ginta hoon."),
        ]
    if w & {"pending", "fms", "late", "follow", "followup", "doer", "task", "tasks"}:
        sheet_sql = _sheet_pending_sql(system)
        if sheet_sql:
            steps = [("sql_query", {"sql": sheet_sql}, "FMS Google Sheet (synced table) mein planned date nikal gayi aur actual khali hai, wo tasks nikaalta hoon.")]
        else:
            steps = [("sql_query", {"sql": PENDING_SQL}, "FMS mein planned date nikal gayi aur actual khali hai, wo tasks nikaalta hoon.")]
        if wants_send:
            steps.append(("wa_send", None, "Ab late doers ko WhatsApp reminder bhejne ke liye approval maangta hoon."))
        if "- fms:" in system and "skill_read" in tool_names:
            steps.insert(0, ("skill_read", {"skill": "fms"}, "Pehle company ki FMS skill (Rahul Jain method) padhta hoon."))
        return "pending", steps
    if w & {"outstanding", "payment", "due", "overdue", "receivable", "party", "parties"}:
        return "outstanding", [("sql_query", {"sql": OUTSTANDING_SQL}, "90 din se zyada overdue invoices party-wise nikaalta hoon.")]
    return "chat", []


def _chat_reply(question: str) -> str:
    """Demo mode has no real model: answer small talk politely, in the user's script, and say what works."""
    hindi = any("\u0900" <= ch <= "\u097f" for ch in question)
    w = _words(question)
    english = bool(w) and not hindi and not (w & {"kya", "hai", "ho", "kaise", "kaisa", "haal", "mujhe", "batao", "karo", "kitne", "kaun"})
    if hindi:
        return ("नमस्ते! मैं BSM AI हूँ। अभी **डेमो मोड** चल रहा है, इसलिए मैं सिर्फ़ कंपनी डेटा के कुछ सवाल समझ पाता हूँ, "
                "जैसे FMS के pending tasks, PO, outstanding या policy। असली AI मॉडल जुड़ते ही हर सवाल का जवाब दूँगा।")
    if english:
        return ("Hello! I'm BSM AI. Right now I'm in **demo mode**, so I can only handle a few company-data questions, "
                "such as pending FMS tasks, POs, outstanding payments or policies. Once a real AI model is connected I'll answer anything.")
    return ("Hello! Main BSM AI hoon. Abhi **Demo mode** chal raha hai, isliye main sirf company data ke kuch sawaal samajh paata hoon, "
            "jaise FMS ke pending tasks, PO, outstanding ya policy. Asli AI model judte hi har sawaal ka jawab dunga.")


def _table(result: dict, max_rows: int = 15) -> str:
    cols = result.get("columns") or []
    rows = result.get("rows") or []
    if not cols:
        return ""
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    body = "".join("| " + " | ".join(str(v) for v in r) + " |\n" for r in rows[:max_rows])
    return head + body


class DemoProvider:
    name = "demo"

    async def complete(self, model, system, messages, tools: list[ToolSpec], effort="medium") -> LLMResult:
        await asyncio.sleep(0.5)
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        question = messages[last_user]["content"]
        after = messages[last_user + 1:]
        done_calls = [tc for m in after if m["role"] == "assistant" for tc in m.get("tool_calls", [])]
        results = [r for m in after if m["role"] == "tool" for r in m["results"]]
        kind, plan = _plan(question, system, {t.name for t in tools})
        plan = [p for p in plan if p[0] in {t.name for t in tools}]
        usage = Usage(input_tokens=1800 + 400 * len(after), output_tokens=120)

        if len(done_calls) < len(plan):
            name, args, thought = plan[len(done_calls)]
            if name == "wa_send":
                doers = []
                for r in results:
                    try:
                        data = json.loads(content_text(r["content"]))
                        if data.get("rows"):
                            doers = [row[0] for row in data["rows"]][:5]
                    except (json.JSONDecodeError, KeyError, IndexError):
                        pass
                args = {
                    "to": doers or ["Mukesh K"],
                    "template": "task_reminder",
                    "message": "Namaste {name}, aapke kuch FMS tasks planned date se late hain. Kripya aaj sheet mein update karein.",
                }
            call = ToolCall(id=f"demo_{uuid.uuid4().hex[:10]}", name=name, input=args)
            return LLMResult(text=thought, tool_calls=[call], usage=usage, stop="tool_use", served_model="demo",
                             thinking=f"Sawaal '{kind}' type ka hai. Step {len(done_calls) + 1}: {name}.",
                             raw={"provider": "demo"})

        return LLMResult(text=self._answer(kind, question, results), tool_calls=[], usage=Usage(1800, 380),
                         stop="end", served_model="demo", raw={"provider": "demo"})

    def _answer(self, kind: str, question: str, results: list[dict]) -> str:
        parsed = []
        for r in results:
            try:
                parsed.append(json.loads(content_text(r["content"])))
            except json.JSONDecodeError:
                parsed.append({"text": content_text(r["content"])})
        last = parsed[-1] if parsed else {}

        if kind == "po":
            rows = last.get("rows", [])
            total_lines = sum(r[1] for r in rows)
            total_value = sum(r[2] for r in rows)
            return (
                f"PO lines teen routes mein bati hain. Kul **{total_lines:,} lines**, net value **₹{total_value:,.2f} lakh**.\n\n"
                + _table(last)
                + "\n**Rule:** quotation link hai to quotation route; nahi hai par indent ya rate-list link hai to rate-list route; "
                "dono nahi to direct PO.\n\nDirect PO wali lines bina comparison ke gayi hain, inhe pehle check karna chahiye."
            )
        if kind == "pending":
            sql_res = next((p for p in parsed if "columns" in p), {})
            rows = sql_res.get("rows", [])
            total = sum(r[2] for r in rows)
            text = f"Abhi **{total} FMS tasks** pending hain (planned date nikal gayi, actual khali). Doer-wise:\n\n" + _table(sql_res)
            action = parsed[-1] if parsed and "columns" not in parsed[-1] and "skill" not in parsed[-1] else None
            if action:
                if action.get("status") == "cancelled":
                    text += "\nAapne WhatsApp reminder **cancel** kiya, isliye koi message nahi gaya."
                else:
                    text += f"\nWhatsApp reminder **{action.get('queued', 0)} logon** ko queue ho gaya (demo mode: asli message nahi gaya)."
            else:
                text += "\nChaho to bolo \"inhe WhatsApp reminder bhejo\", main approval ke liye card dikhaunga."
            return text
        if kind == "drive":
            files = last.get("files", [])
            if not files:
                return "Shared Google Drive folder mein abhi koi file nahi mili."
            lines = [f"| {f['name']} | {f['type']} | {f['path']} |" for f in files[:20]]
            return (f"Shared Drive folder mein **{last.get('count', len(files))} files** hain:\n\n| File | Type | Folder path |\n|---|---|---|\n"
                    + "\n".join(lines) + "\n\nDocs/PDF document search mein judte hain; FMS jaisi sheet Plugins page se table mein sync hoti hai.")
        if kind == "outstanding":
            return "90 din se zyada overdue parties (sabse zyada outstanding pehle):\n\n" + _table(last) + \
                "\nSalesman column se pata chalega kisko follow-up karna hai."
        if kind == "docs":
            hits = last.get("results", [])
            if not hits:
                return "Ye baat company documents mein nahi mili."
            lines = [f"- {h['text']} *(source: {h['source']}{', ' + h['section'] if h['section'] else ''})*" for h in hits[:3]]
            return "Documents mein ye mila:\n\n" + "\n".join(lines)
        return _chat_reply(question)
