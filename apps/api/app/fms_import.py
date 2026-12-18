"""FMS panel: the department-wise system list an admin pastes or uploads (CSV or TSV). Pure: no database.

The first line names the columns (any order, any case): Department, System, Format, Link, Status.
"""

import csv
import io
import re

COLUMNS = ("department", "system", "format", "link", "status")
_SHEET = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})")


def parse(text: str) -> list[dict]:
    text = (text or "").lstrip("﻿")
    lines = text.splitlines()
    first = next((ln for ln in lines if ln.strip()), "")
    reader = csv.reader(io.StringIO(text), delimiter="\t" if "\t" in first else ",")
    header: list[str] | None = None
    out = []
    for row in reader:
        if not any(c.strip() for c in row):
            continue
        if header is None:
            header = [c.strip().lower() for c in row]
            if "department" not in header or "system" not in header:
                raise ValueError("The first line must hold the column names: Department, System, Format, Link, Status")
            continue
        cells = dict(zip(header, (c.strip() for c in row)))
        out.append({k: cells.get(k, "") for k in COLUMNS})
    if header is None:
        raise ValueError("The list is empty")
    return out


def sheet_id(link: str) -> str:
    m = _SHEET.search(link or "")
    return m.group(1) if m else ""


def is_sheet_system(fmt: str) -> bool:
    """FMS and checklists live in Google Sheets and are scored; others (Looker, AppSheet...) stay links."""
    f = (fmt or "").lower()
    return "fms" in f or "checklist" in f
