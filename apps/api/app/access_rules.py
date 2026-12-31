"""What each /api route needs. The login check in main.py refuses anything this table does not allow, and a route that is
not listed is for admins only. tests/test_access_rules.py fails when a new route has no rule.

need: "open" (no login), "signed_in", "admin", or "module:level", several joined by "|" (any one is enough).
A pattern ending in * also covers everything below it. The first matching rule wins.
Limits inside a module (own departments, own reports, system skills) are checked by the route itself.
"""

import re
from functools import lru_cache

from . import auth
from .access import Person

READ, WRITE, ANY = "read", "write", "any"

RULES: list[tuple[str, str, str]] = [
    (READ, "/api/me", "signed_in"),
    (WRITE, "/api/auth/google/disconnect", "signed_in"),

    (WRITE, "/api/chat", "chat:view"),
    (WRITE, "/api/chat-files*", "chat:view"),  # each person's own files only (checked in the route)
    (ANY, "/api/voice*", "chat:view"),
    (WRITE, "/api/approvals*", "chat:view"),
    (ANY, "/api/conversations*", "chat:view"),
    (ANY, "/api/files*", "chat:view"),
    (WRITE, "/api/messages*", "chat:view"),
    (READ, "/api/exports/csv", "chat:view"),
    (WRITE, "/api/exports/sheet", "chat:view"),
    (READ, "/api/drive/sheet-picker", "chat:view|fms:edit"),

    (READ, "/api/models", "chat:view|models:view|bots:view|logs:view"),
    (WRITE, "/api/models*", "models:edit"),
    (WRITE, "/api/routing", "models:edit"),
    (READ, "/api/usage", "usage:view"),
    (READ, "/api/memory", "memory:view"),
    (WRITE, "/api/memory*", "memory:edit"),
    (WRITE, "/api/verified-queries*", "memory:edit"),
    (READ, "/api/my-memory", "chat:view"),  # each person's own lines only (checked in the route)
    (WRITE, "/api/my-memory*", "chat:view"),
    (READ, "/api/bots", "chat:view|bots:view"),
    (WRITE, "/api/bots*", "bots:edit"),
    (READ, "/api/skills", "skills:view|fms:view"),
    (WRITE, "/api/skills*", "skills:edit|fms:edit"),

    (READ, "/api/sheet-changes", "drive_changes:view"),
    (WRITE, "/api/sheet-changes*", "drive_changes:edit"),
    (READ, "/api/drive-changes", "drive_changes:view"),
    (WRITE, "/api/drive-changes*", "drive_changes:edit"),
    (READ, "/api/exports", "saved_reports:view"),
    (READ, "/api/artifacts*", "saved_reports:view"),
    (WRITE, "/api/artifacts*", "saved_reports:edit"),
    (READ, "/api/reports", "reports:view"),
    (WRITE, "/api/reports*", "reports:edit"),
    (READ, "/api/watches", "reports:view"),
    (WRITE, "/api/watches*", "reports:edit"),
    (READ, "/api/runs*", "logs:view"),
    (READ, "/api/evals*", "logs:view"),
    (WRITE, "/api/evals*", "logs:edit"),

    (READ, "/api/my-score", "signed_in"),  # the person's own score only, by their login email
    (READ, "/api/fms/doers", "fms:edit"),  # phone numbers
    (READ, "/api/fms/employees", "fms:edit"),
    (READ, "/api/fms/people", "fms:edit"),
    (READ, "/api/fms/reminders", "fms:edit"),
    (READ, "/api/fms*", "fms:view"),
    (WRITE, "/api/fms*", "fms:edit"),
    (READ, "/api/departments*", "fms:view"),
    (WRITE, "/api/departments*", "fms:edit"),

    (READ, "/api/plugins", "connectors:view|chrome:view|computer:view|phone:view|bots:view"),
    (WRITE, "/api/plugins*", "connectors:edit"),
    (WRITE, "/api/mcp/servers*", "connectors:edit"),
    (READ, "/api/drive*", "connectors:view"),
    (WRITE, "/api/drive*", "connectors:edit"),
    (WRITE, "/api/pc/link", "computer:view|phone:view"),
    (WRITE, "/api/pc/mine", "computer:view"),
    (READ, "/api/pc/devices", "connectors:view|computer:view|phone:view"),
    (WRITE, "/api/pc/devices", "connectors:edit"),
    (WRITE, "/api/pc/devices*", "connectors:edit|computer:view|phone:view"),
    (ANY, "/api/chrome/devices*", "chrome:view"),

    (ANY, "/api/access*", "admin"),
    (READ, "/api/outbox", "admin"),
    (READ, "/api/warehouse", "admin"),
]


@lru_cache(maxsize=None)
def _pattern(p: str) -> re.Pattern:
    return re.compile(re.escape(p[:-1]) + r"(/.*)?" if p.endswith("*") else re.escape(p))


def rule_for(method: str, path: str) -> tuple[str, str, str] | None:
    kind = READ if method in ("GET", "HEAD") else WRITE
    return next((r for r in RULES if r[0] in (ANY, kind) and _pattern(r[1]).fullmatch(path)), None)


def need_for(method: str, path: str) -> str:
    if auth.is_open(path, method):
        return "open"
    rule = rule_for(method, path)
    return rule[2] if rule else "admin"


def allowed(who: Person, need: str) -> bool:
    if need in ("open", "signed_in") or who.admin:
        return True
    return need != "admin" and any(who.can(*n.split(":")) for n in need.split("|"))
