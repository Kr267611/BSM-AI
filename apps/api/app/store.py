"""App state in Postgres: chats, usage ledger, memory, saved items, plugins, settings."""

import json
import time
import uuid

from . import db
from .catalog import DEFAULT_ROUTING

# JSON-ish columns stay TEXT so the API code reads them the same way as before.
SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, title TEXT, created_at DOUBLE PRECISION,
    updated_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, conversation_id TEXT, role TEXT, content TEXT,
    meta TEXT, created_at DOUBLE PRECISION);
CREATE INDEX IF NOT EXISTS messages_conv_idx ON messages (conversation_id, created_at);
CREATE TABLE IF NOT EXISTS usage (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, conversation_id TEXT, model TEXT,
    provider TEXT, purpose TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER,
    cost_inr DOUBLE PRECISION);
CREATE INDEX IF NOT EXISTS usage_ts_idx ON usage (ts);
CREATE TABLE IF NOT EXISTS memory (id TEXT PRIMARY KEY, text TEXT, created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS verified_queries (id TEXT PRIMARY KEY, question TEXT, sql TEXT, created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS artifacts (id TEXT PRIMARY KEY, title TEXT, columns TEXT, rows TEXT, sql TEXT,
    created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, name TEXT, question TEXT, schedule TEXT, channel TEXT,
    enabled INTEGER, last_run DOUBLE PRECISION, last_result TEXT);
CREATE TABLE IF NOT EXISTS watches (id TEXT PRIMARY KEY, name TEXT, sql TEXT, op TEXT, threshold DOUBLE PRECISION,
    channel TEXT, enabled INTEGER, last_value DOUBLE PRECISION, last_checked DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS plugins (id TEXT PRIMARY KEY, name TEXT, description TEXT, category TEXT, status TEXT,
    enabled INTEGER, tools TEXT, needs_approval TEXT, settings TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, channel TEXT, recipient TEXT, body TEXT, status TEXT,
    created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS feedback (message_id TEXT PRIMARY KEY, rating INTEGER, note TEXT, created_at DOUBLE PRECISION);
"""

APP_TABLES = {"conversations", "messages", "usage", "memory", "verified_queries", "artifacts", "reports", "watches",
              "plugins", "settings", "outbox", "feedback", "doc_files", "doc_chunks"}

PLUGINS = [
    ("warehouse", "ERP warehouse (SQL)", "Decent ERP ka synced data: PO, invoices, parties. Sirf read.", "Data",
     "connected", 1, ["sql_list_tables", "sql_describe", "sql_query"], []),
    ("docs", "Documents (RAG)", "SOPs, policies, contracts. Har jawab source ke saath.", "Data",
     "connected", 1, ["docs_search"], []),
    ("google_sheets", "Google Sheets", "FMS / MIS sheet ka link paste karo, agent use padh lega.", "Data",
     "demo", 1, ["sheet_append_row"], ["sheet_append_row"]),
    ("whatsapp", "WhatsApp Business", "Reminders, alerts aur approvals phone pe. Bhejne se pehle approval.", "Messaging",
     "demo", 1, ["wa_send"], ["wa_send"]),
    ("database", "Database", "Postgres / MySQL / MongoDB: FMS-BSM, VMS, inventory app.", "Data",
     "not_connected", 0, [], []),
    ("file_export", "File / Export folder", "CSV/Excel export folder (Tally jaise software).", "Data",
     "not_connected", 0, [], []),
    ("rest_api", "REST API", "OpenAPI spec se tools apne aap ban jaate hain.", "Developer",
     "not_connected", 0, [], []),
    ("email", "Email (Gmail)", "Email draft aur bhejna, approval ke saath.", "Messaging",
     "not_connected", 0, [], []),
    ("n8n", "n8n workflows", "Pehle se bane n8n workflows, har workflow ek tool.", "Developer",
     "not_connected", 0, [], []),
]


def init() -> None:
    db.APP_TABLES.update(APP_TABLES)
    with db.connection() as con:
        con.execute(SCHEMA)
        for p in PLUGINS:
            con.execute(
                "INSERT INTO plugins VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                (p[0], p[1], p[2], p[3], p[4], p[5], json.dumps(p[6]), json.dumps(p[7]), "{}"),
            )
        if con.execute("SELECT 1 FROM reports LIMIT 1").fetchone():
            return
        now = time.time()
        con.execute("INSERT INTO reports VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "Roz subah pending FMS tasks", "FMS mein kaunse tasks pending hain?", "Daily 09:00",
                     "WhatsApp (owner)", 1, None, None))
        con.execute("INSERT INTO reports VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "Hafte ki overdue parties", "90 din se zyada outstanding wali parties", "Mon 10:00",
                     "Email (accounts)", 1, None, None))
        con.execute("INSERT INTO watches VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "Pending FMS tasks 25 se zyada",
                     "SELECT COUNT(*) FROM fms_tasks WHERE actual_date IS NULL AND planned_date < CURRENT_DATE",
                     ">", 25, "WhatsApp (owner)", 1, None, None))
        con.execute("INSERT INTO watches VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "Direct PO lines 100 se zyada",
                     "SELECT COUNT(*) FROM po_lines WHERE quotation_no IS NULL AND indent_no IS NULL AND rate_list_id IS NULL",
                     ">", 100, "WhatsApp (purchase head)", 1, None, None))
        con.execute("INSERT INTO memory VALUES (%s,%s,%s)", (_id(), "Numbers lakh/crore mein dikhao.", now))
        con.execute("INSERT INTO memory VALUES (%s,%s,%s)", (_id(), "Meri company BHASKAR SILK MILLS hai.", now))


def _id() -> str:
    return uuid.uuid4().hex[:12]


rows = db.rows
execute = db.execute


# ---- settings -------------------------------------------------------------

def get_setting(key: str, default):
    r = rows("SELECT value FROM settings WHERE key=%s", (key,))
    return json.loads(r[0]["value"]) if r else default


def set_setting(key: str, value) -> None:
    execute("INSERT INTO settings(key, value) VALUES(%s,%s) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)))


def routing_policy() -> dict:
    return {**DEFAULT_ROUTING, **get_setting("routing", {})}


def disabled_models() -> list[str]:
    return get_setting("disabled_models", [])


# ---- conversations --------------------------------------------------------

def ensure_conversation(conv_id: str | None, first_message: str) -> str:
    now = time.time()
    if conv_id and rows("SELECT 1 FROM conversations WHERE id=%s", (conv_id,)):
        execute("UPDATE conversations SET updated_at=%s WHERE id=%s", (now, conv_id))
        return conv_id
    conv_id = conv_id or _id()
    title = first_message.strip().replace("\n", " ")[:70]
    execute("INSERT INTO conversations VALUES (%s,%s,%s,%s)", (conv_id, title, now, now))
    return conv_id


def add_message(conv_id: str, role: str, content: str, meta: dict | None = None) -> str:
    mid = _id()
    execute("INSERT INTO messages VALUES (%s,%s,%s,%s,%s,%s)", (mid, conv_id, role, content, json.dumps(meta or {}), time.time()))
    return mid


def record_usage(conv_id: str | None, model: str, provider: str, purpose: str, u, cost: float) -> None:
    execute(
        "INSERT INTO usage(ts, conversation_id, model, provider, purpose, input_tokens, output_tokens, cache_read_tokens, cost_inr)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (time.time(), conv_id, model, provider, purpose, u.input_tokens, u.output_tokens, u.cache_read_tokens, cost),
    )


def month_spend_inr() -> float:
    start = time.mktime(time.localtime()[:2] + (1, 0, 0, 0, 0, 0, -1))
    r = rows("SELECT COALESCE(SUM(cost_inr),0) AS s FROM usage WHERE ts >= %s", (start,))
    return float(r[0]["s"])


def memory_texts() -> list[str]:
    return [r["text"] for r in rows("SELECT text FROM memory ORDER BY created_at")]


def verified_queries() -> list[dict]:
    return rows("SELECT question, sql FROM verified_queries ORDER BY created_at DESC LIMIT 20")
