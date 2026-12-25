"""Which tools Claude gets only after searching for them. Pure: no database, no network.

Every tool's description goes to the model with each question, which is most of what a short question costs. The tools of
Chrome, the phone, PCs, connected servers and Drive changes are needed in few questions, so on Claude they are sent as
"defer_loading": Claude sees one line per group (note) and loads the tools with its search tool when it needs them.
Other models have no such search and get every tool. A tool without a group here is always loaded.
"""

import re
from typing import Iterable

from .base import ToolSpec

SEARCH = {"type": "tool_search_tool_regex_20251119", "name": "tool_search_tool_regex"}
SEARCH_LIMIT = 40  # a whole group in one search (the default is 5 tools)

# The start of the tool names -> what the group is for. pc_<id>__ and <server>__ groups are named by their tools.
GROUPS = {
    "chrome_": "use the person's own Chrome: open sites, read pages, click, type, screenshots",
    "fms_scoring": "how the FMS score is worked out, and one system's own method",
    "fms_systems": "the FMS systems: sheets, stages, doers, state, last read",
    "fms_sheet_tab": "any tab of an FMS sheet: the list of tabs, its rows, search, exact totals",
    "fms_sheet_rows": "live rows and formulas of an FMS sheet",
    "fms_refresh": "read an FMS sheet again now",
    "fms_problems": "what is wrong in an FMS sheet: mistyped dates, formula errors, headings, the company's score",
    "fms_fix_preview": "correct cells or formulas in an FMS sheet: the plan",
    "fms_fix_apply": "write that plan after the person approves",
    "fms_questions": "what is still unclear about an FMS sheet: its open questions for people, and their answers",
    "fms_answer": "save the person's answers to those questions, after a card",
    "sheet_edit_": "change cells in a Google Sheet of the shared BSM AI folder",
    "mydrive_change_": "change files in the person's own Google Drive: rename, move, Trash, restore, Google Doc text",
    "mydrive_sheet_edit_": "change cells in a Google Sheet of the person's own Drive",
    "mydrive_create_sheet": "make a new Google Sheet in the person's own Drive",
    "attached_sheet_total": "totals, counts and party-wise sums of a sheet attached to this chat",
}
_LABEL = re.compile(r"^\[([^\]\n]{1,80})\]")


def group_of(name: str) -> str | None:
    """The group a tool is searched by, or None: it is always loaded."""
    server, sep, _ = name.partition("__")
    if sep:
        return server + sep
    return next((g for g in GROUPS if name.startswith(g)), None)


def note(specs: Iterable[ToolSpec]) -> str:
    """What the instructions say about the tools that wait, one line per group; "" when none does."""
    lines: dict[str, str] = {}
    for s in specs:
        g = group_of(s.name)
        if g and g not in lines:
            label = _LABEL.match(s.description)
            lines[g] = GROUPS.get(g) or (label[1] if label else g.rstrip("_"))
    if not lines:
        return ""
    return ("You have more tools than the ones loaded now. When a task needs one of the groups below, or these "
            f"instructions name a tool you do not see, load it first with {SEARCH['name']}: the group's pattern and "
            f"limit {SEARCH_LIMIT} load the whole group at once. Never say you cannot do something from this list "
            "before searching. Small talk needs no search.\n"
            + "\n".join(f"- '{g}': {what}" for g, what in lines.items()))


def without_missing(content: list[dict], known: set[str], searching: bool) -> list[dict]:
    """Claude's own earlier blocks, without found tools it does not get any more (it refuses a request that names one),
    and without old searches when this request has no search tool. Unchanged content is returned as it is."""
    out, changed = [], False
    for b in content:
        if b.get("type") == "server_tool_use" and b.get("name") == SEARCH["name"] and not searching:
            changed = True
            continue
        if b.get("type") == "tool_search_tool_result":
            if not searching:
                changed = True
                continue
            inner = b.get("content") or {}
            refs = inner.get("tool_references") or []
            keep = [r for r in refs if r.get("tool_name") in known]
            if len(keep) != len(refs):
                b, changed = {**b, "content": {**inner, "tool_references": keep}}, True
        out.append(b)
    if not changed:
        return content
    return out or [{"type": "text", "text": "(no text)"}]
