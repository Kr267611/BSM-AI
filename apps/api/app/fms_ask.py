"""The FMS Bot asks the questions about a system's sheet in the chat (fms_answers) and saves what the person answers, after a card."""

from . import access, fms_answers, fms_layout, fms_questions as fq
from .errors import ToolInputError
from .fms_chat import _SYSTEM, _mine, _system

MAX_ASKED = 25     # questions in one answer
MAX_COLUMNS = 60   # columns named per tab
MAX_SYSTEMS = 40

QUESTIONS_DESCRIPTION = (
    "What the connected FMS sheets, checklists and task lists do not say and the score can't be counted right without: a stage that names "
    "no doer, or a Plan / Actual column that can't be told. Without 'system': the systems with open questions, those with the most first. "
    "With 'system': its open questions (id, 'why') and the sheet's columns. 'show'='sure' lists what BSM AI understood by itself and "
    "counts with: what kind of system it is, whether all stages get their Actual date together at the end, each stage's Plan and Actual "
    "column, doer, condition for another doer and what the Plan date is counted from, and each doer ('why': what is unusual there; no "
    "'guess': the sheet does not say it, and the score does not need it). Never ask about those; use their ids "
    "when the person says that one is wrong, or tells who a role such as \"HOD\" is. 'show'='answered' lists the answers people gave. 'about' keeps one stage or doer.")
QUESTIONS_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "system": _SYSTEM, "show": {"type": "string", "enum": ["open", "sure", "answered"]},
    "about": {"type": "string", "description": "Only this stage or doer: part of its name"}}}

ANSWER_DESCRIPTION = (
    "Save the person's answers to questions of fms_questions. They change how the system is scored (its Plan / Actual columns and doers) and "
    "are written into its skill; the Google Sheet is not touched. The person sees every answer on a card first. Only what the person said: "
    "never answer for them. choice for a question with choices; name for a person, with emp_id when they give it (a doer is a person, never a role "
    "such as HOD). agree=true takes BSM AI's guess. Otherwise: column (letter) for Plan / Actual; column or name for the doer; rules "
    "for a doer on a condition ([] = always the same doer); text for the others.")
ANSWER_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["system", "answers"], "properties": {
    "system": _SYSTEM,
    "answers": {"type": "array", "minItems": 1, "items": {"type": "object", "additionalProperties": False, "required": ["id"], "properties": {
        "id": {"type": "string", "description": "The question's id"},
        "agree": {"type": "boolean", "description": "The person agrees with the guess"},
        "column": {"type": "string", "description": "Column letter, e.g. F"},
        "name": {"type": "string", "description": "The doer's name"},
        "text": {"type": "string"}, "choice": {"type": "string"}, "emp_id": {"type": "string", "description": "The person's employee ID"},
        "rules": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["column", "is", "doer"], "properties": {
            "column": {"type": "string", "description": "Letter of the column that decides"},
            "is": {"type": "string", "description": "What the cell says, e.g. Export"}, "doer": {"type": "string"}}}}}}}}}


def fms_questions(args: dict) -> dict:
    mine = _mine()
    if not str(args.get("system") or "").strip():
        o = fms_answers.overview({d["id"] for d in mine})
        rows = [{k: x[k] for k in ("system", "department", "open")} for x in o["systems"] if x["open"]]
        return {"open": o["open"], "systems_with_open_questions": len(rows), "systems_not_connected_yet": o["not_connected"], "systems": rows[:MAX_SYSTEMS]}
    s = fms_answers.of_system(_system(args, mine)["id"])
    out = {"system": s["system"], "open": s["open"], "sure": s["sure"], "answered": s["answered"]}
    if not s["ready"]:
        return {**out, "note": s["note"]}

    def short(q: dict) -> dict:
        return {k: v for k, v in {"id": q["key"], "tab": q["tab"], "stage": q["stage"], "ask": q["ask"], "answer_with": q["kind"], "choices": q.get("choices"), "guess": q["guess_text"],
                                  "why": q["why"], "answer": q["answer"], "by": q["by"]}.items() if v}
    show, about = args.get("show"), str(args.get("about") or "").strip().casefold()
    asked = [q for q in s["questions"] if about in q["stage"].casefold() or about in q.get("word", "").casefold()]
    if show == "answered":
        return {**out, "answers": [short(q) for q in asked if q["answer"]]}
    if show == "sure":
        still = [q for q in asked if not (q["open"] or q["answer"] or q["optional"])]
    else:
        still = sorted((q for q in asked if q["open"] or q["optional"] and not q["answer"]), key=lambda q: q["optional"])
    shown = still[:MAX_ASKED]
    tabs = {q["tab"] for q in shown if q["kind"] in (fq.COLUMN, fq.DOER, fq.RULE)}
    return {**out, "questions": [short(q) for q in shown], "more": len(still) - len(shown),
            "columns": {t: [{"column": c["letter"], "heading": c["head"], "has": c["values"][:6]} for c in s["columns"][t][:MAX_COLUMNS]] for t in tabs}}


def _index(letters) -> int:
    text = str(letters or "").strip().upper()
    c = next((i for i in range(fq.MAX_COLS) if fms_layout.column(i) == text), None)
    if c is None:
        raise ToolInputError(f"'{letters}' is not a column letter")
    return c


def _value(a: dict, q: dict) -> dict:
    if a.get("agree"):
        if q["guess"] is None:
            raise ToolInputError(f"There is no guess to agree with for \"{q['ask']}\"; ask the person")
        return q["guess"]
    if a.get("rules") is not None:
        return {"rules": [{"col": _index(r.get("column")), "is": r.get("is"), "doer": r.get("doer")} for r in a["rules"]]}
    if a.get("column"):
        return {"col": _index(a["column"])}
    return {k: a.get(k) for k in ("name", "text", "choice", "emp_id")}


def _wanted(args: dict) -> tuple[dict, list[dict]]:
    """The system and its answers in the form fms_answers takes."""
    s = _system(args, _mine())
    asked = {q["key"]: q for q in fms_answers.of_system(s["id"])["questions"]}
    out = []
    for a in args.get("answers") or []:
        q = asked.get(str(a.get("id") or ""))
        if not q:
            raise ToolInputError(f"No question with the id '{a.get('id')}' in {s['name']}. Call fms_questions again.")
        out.append({"key": q["key"], "value": _value(a, q)})
    return s, out


def refused(args: dict) -> str | None:
    """Asked before the card: an answer that can't be saved is said to the model, not shown to the person."""
    try:
        s, answers = _wanted(args)
        fms_answers.checked(s["id"], answers)
    except (ToolInputError, ValueError, KeyError) as e:
        return str(e)
    return None


def card(args: dict) -> dict:
    s, answers = _wanted(args)
    rows = [{"key": q["key"], "tab": q["tab"], "stage": q["stage"], "ask": q["ask"], "before": q["answer"] or q["guess_text"], "after": q["new_text"]}
            for q in fms_answers.checked(s["id"], answers)]
    return {"kind": "answers", "system": s["name"], "count": len(rows), "rows": rows}


async def fms_answer(args: dict) -> dict:
    s, answers = _wanted(args)
    try:
        out = await fms_answers.answer(s["id"], answers, access.CURRENT.get().email)
    except ValueError as e:
        raise ToolInputError(str(e)) from e
    read = out["refresh"]
    return {"system": s["name"], "saved": out["saved"], "open": out["open"], "score_counted_again": bool(read and read.get("ok")),
            **({"error": read["error"]} if read and read.get("error") else {})}
