"""FMS panel: a first draft of a system's skill ("kaam ka tareeka"), written from its confirmed sheet layout.
Pure: no database. The admin can edit the text; an edited skill is never redrafted (departments.save_system_skill).
"""

LABELS = ("what", "who", "how", "when")


def _text(v) -> str:
    return " ".join(str(v if v is not None else "").split())


def _cell(values: list[list], r: int, c: int):
    return values[r][c] if 0 <= r < len(values) and 0 <= c < len(values[r]) else ""


def _first(values: list[list], r: int, cols: range) -> str:
    return next((t for c in cols if (t := _text(_cell(values, r, c)))), "")


def read_rules(values: list[list]) -> list[dict]:
    """The Rules tab: one row per Stage + Status, with the Next Stage it leads to. [] when the tab looks different."""
    for h in range(min(5, len(values))):
        head = [_text(v).lower() for v in values[h]]
        stage = next((c for c, v in enumerate(head) if v == "stage"), None)
        status = next((c for c, v in enumerate(head) if v == "status"), None)
        nxt = next((c for c, v in enumerate(head) if v.startswith("next")), None)
        if None not in (stage, status, nxt):
            out = []
            for row in values[h + 1:]:
                item = {"stage": _text(_cell([row], 0, stage)), "status": _text(_cell([row], 0, status)),
                        "next": _text(_cell([row], 0, nxt))}
                if item["stage"] and item["status"]:
                    out.append(item)
            return out
    return []


def _stage_lines(layout: dict, values: list[list]) -> tuple[list[str], list[str]]:
    """One tab's own lines (What / How of the whole tab) and its numbered stages."""
    h = layout["header_row"] - 1
    stages = layout["stages"]
    header = [_text(v) for v in (values[h] if h < len(values) else [])]
    first_plan = stages[0]["plan_col"] if stages else 0
    label_rows = [(r, _text(_cell(values, r, 0)).lower()) for r in range(h)]
    label_rows = [(r, lab) for r, lab in label_rows if lab in LABELS]

    general = [f"- {lab.capitalize()}: {v}" for r, lab in label_rows if (v := _first(values, r, range(1, first_plan)))]
    lines = []
    for i, s in enumerate(stages):
        end = stages[i + 1]["plan_col"] if i + 1 < len(stages) else len(header)
        lines.append(f"{i + 1}. {s['name']} — doer: {s['doer'] or 'from the sheet\'s doer column'}")
        for r, lab in label_rows:
            if lab != "who" and (v := _first(values, r, range(s["plan_col"], end))):
                lines.append(f"   - {lab.capitalize()}: {v}")
        cols = [("Plan", s["plan_col"]), ("Actual", s["actual_col"]), ("Status", s.get("status_col"))]
        named = [f"{k} column: {header[c]}" for k, c in cols if c is not None and c < len(header) and header[c]]
        if named:
            lines.append("   - " + ", ".join(named))
    return general, lines


def draft(system_name: str, department: str, tab: str, layout: dict, values: list[list],
          rules: list[dict] | None = None, more: list[tuple[str, dict, list[list]]] = ()) -> str:
    """`more`: (tab, layout, values) of the other tabs that count for this system."""
    row = "Each row is one job; each stage has its own Plan and Actual date."
    where = f"Sheet tabs: {', '.join([tab, *(t for t, _, _ in more)])}, counted together" if more else f"Sheet tab: {tab or 'the first tab'}"
    lines = [f"# {system_name}", "", f"A system of the {department} department. {where}. {row}", ""]
    if more:
        lines += ["## Stages", ""]
        for t, lay, grid in [(tab, layout, values), *more]:
            general, stages = _stage_lines(lay, grid)
            lines += [f"### {t}", "", *general, *([""] if general else []), *stages, ""]
        lines.pop()
    else:
        general, stages = _stage_lines(layout, values)
        lines += [*general, *([""] if general else []), "## Stages", "", *stages]
    if rules:
        lines += ["", "## Flow (Rules tab)", "",
                  "The doer picks a Status for the stage; the Rules tab says which stage comes next. CLOSED = job closed."]
        lines += [f"- {r['stage']} with {r['status']} → {r['next'] or '(empty)'}" for r in rules[:80]]
    lines += ["", "## Final Status", "",
              "- \"Sx pending - doer\": the job is waiting at that stage. \"CLOSED at Sx - status\": the job is closed.",
              "- \"CHECK STATUS\" means the Rules tab has no row for that Stage + Status (the sheet owner adds it)."]
    lines += ["", "## How the score is worked out", "",
              "- Planned = jobs whose Plan date is in the date range; Actual filled = Done; Actual <= Plan = on time.",
              "- Late = Done - on time; Pending = Planned - Done.",
              "- Score = -(Pending + Late / 2) / Planned x 100 (0 is best, -100 means nothing was done).",
              "- Score over several days: do not add up daily rows; count each job once.",
              "- The department score adds up the jobs of this and the other systems (not an average)."]
    return "\n".join(lines)
