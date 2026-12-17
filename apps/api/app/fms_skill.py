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


def draft(system_name: str, department: str, tab: str, layout: dict, values: list[list],
          rules: list[dict] | None = None) -> str:
    h = layout["header_row"] - 1
    stages = layout["stages"]
    header = [_text(v) for v in (values[h] if h < len(values) else [])]
    first_plan = stages[0]["plan_col"] if stages else 0
    label_rows = [(r, _text(_cell(values, r, 0)).lower()) for r in range(h)]
    label_rows = [(r, lab) for r, lab in label_rows if lab in LABELS]

    lines = [f"# {system_name}", "",
             f"{department} department ka system. Sheet ka tab: {tab or 'pehla tab'}. "
             f"Har row ek kaam hai; har stage ka apna Plan aur Actual date hai.", ""]
    general = [(lab, v) for r, lab in label_rows if (v := _first(values, r, range(1, first_plan)))]
    if general:
        lines += [f"- {lab.capitalize()}: {v}" for lab, v in general] + [""]

    lines += ["## Stages", ""]
    for i, s in enumerate(stages):
        end = stages[i + 1]["plan_col"] if i + 1 < len(stages) else len(header)
        lines.append(f"{i + 1}. {s['name']} — doer: {s['doer'] or 'sheet ke doer column se'}")
        for r, lab in label_rows:
            if lab != "who" and (v := _first(values, r, range(s["plan_col"], end))):
                lines.append(f"   - {lab.capitalize()}: {v}")
        cols = [("Plan", s["plan_col"]), ("Actual", s["actual_col"]), ("Status", s.get("status_col"))]
        named = [f"{k} column: {header[c]}" for k, c in cols if c is not None and c < len(header) and header[c]]
        if named:
            lines.append("   - " + ", ".join(named))
    if rules:
        lines += ["", "## Flow (Rules tab)", "",
                  "Doer stage ka Status chunta hai; Rules tab batata hai agla stage kaunsa hai. CLOSED = kaam band."]
        lines += [f"- {r['stage']} pe {r['status']} → {r['next'] or '(khaali)'}" for r in rules[:80]]
    lines += ["", "## Final Status", "",
              "- \"Sx pending - doer\": kaam us stage pe ruka hai. \"CLOSED at Sx - status\": kaam band ho gaya.",
              "- \"CHECK STATUS\" dikhe to us Stage + Status ki row Rules tab mein nahi hai (sheet owner jodega)."]
    lines += ["", "## Score kaise nikle", "",
              "- Planned = jin kaamon ka Plan us taareekh-range mein hai; Actual bhara = Done; Actual <= Plan = time pe.",
              "- Late = Done - time pe; Pending = Planned - Done.",
              "- Score = -(Pending + Late / 2) / Planned x 100 (0 sabse achha, -100 kuch nahi hua).",
              "- Kai din ka score: daily rows mat jodo; har kaam ek baar.",
              "- Department ka score is system ke saath baaki systems ke kaam jod ke banta hai (average nahi)."]
    return "\n".join(lines)
