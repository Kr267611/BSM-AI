"""App state in Postgres: chats, usage ledger, memory, saved items, plugins, settings."""

import hashlib
import json
import re
import time
import uuid

from . import db
from .catalog import DEFAULT_ROUTING
from .config import BASE_DIR

SKILLS_DIR = BASE_DIR / "skills"

# JSON-ish columns stay TEXT so the API code reads them the same way as before.
SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, title TEXT, created_at DOUBLE PRECISION,
    updated_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, conversation_id TEXT, role TEXT, content TEXT,
    meta TEXT, created_at DOUBLE PRECISION);
CREATE INDEX IF NOT EXISTS messages_conv_idx ON messages (conversation_id, created_at);
-- Save order: messages saved in one clock tick (15.6 ms on Windows) share created_at, and the id is random.
CREATE SEQUENCE IF NOT EXISTS messages_seq_seq;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS seq BIGINT DEFAULT nextval('messages_seq_seq');
CREATE TABLE IF NOT EXISTS usage (id BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION, conversation_id TEXT, model TEXT,
    provider TEXT, purpose TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER,
    cost_inr DOUBLE PRECISION);
ALTER TABLE usage ADD COLUMN IF NOT EXISTS cache_write_tokens INTEGER DEFAULT 0;
ALTER TABLE usage ADD COLUMN IF NOT EXISTS cache_write_1h_tokens INTEGER DEFAULT 0;
CREATE INDEX IF NOT EXISTS usage_ts_idx ON usage (ts);
CREATE TABLE IF NOT EXISTS memory (id TEXT PRIMARY KEY, text TEXT, created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS verified_queries (id TEXT PRIMARY KEY, question TEXT, sql TEXT, created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS artifacts (id TEXT PRIMARY KEY, title TEXT, columns TEXT, rows TEXT, sql TEXT,
    created_at DOUBLE PRECISION);
ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS sheet_url TEXT NOT NULL DEFAULT '';
ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS created_by TEXT NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS sheets_made (id TEXT PRIMARY KEY, user_email TEXT, title TEXT, url TEXT,
    spreadsheet_id TEXT, conversation_id TEXT, tabs TEXT, created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS files (file_id TEXT PRIMARY KEY, conversation_id TEXT, step INTEGER, name TEXT,
    mime TEXT, created_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS sheet_plans (plan_id TEXT PRIMARY KEY, run_id TEXT, user_email TEXT,
    spreadsheet_id TEXT, spreadsheet_name TEXT, tab TEXT, cells TEXT, warnings TEXT, plan_hash TEXT, status TEXT,
    created_at DOUBLE PRECISION, expires_at DOUBLE PRECISION, receipt TEXT);
ALTER TABLE sheet_plans ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'shared';
CREATE TABLE IF NOT EXISTS drive_plans (plan_id TEXT PRIMARY KEY, run_id TEXT, user_email TEXT, actions TEXT,
    status TEXT, created_at DOUBLE PRECISION, expires_at DOUBLE PRECISION, receipt TEXT);
CREATE TABLE IF NOT EXISTS drive_changes (id TEXT PRIMARY KEY, plan_id TEXT, user_email TEXT, file_id TEXT,
    file_name TEXT, action TEXT, detail TEXT, at DOUBLE PRECISION, undone_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS sheet_changes (id TEXT PRIMARY KEY, plan_id TEXT, run_id TEXT, user_email TEXT,
    spreadsheet_id TEXT, tab TEXT, cell TEXT, before_value TEXT, before_formula TEXT, after TEXT,
    at DOUBLE PRECISION, undone_at DOUBLE PRECISION, undo_of TEXT);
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
CREATE TABLE IF NOT EXISTS bots (id TEXT PRIMARY KEY, name TEXT, description TEXT, color TEXT, instructions TEXT,
    plugins TEXT, model TEXT, starters TEXT, builtin INTEGER, created_at DOUBLE PRECISION);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS bot_id TEXT;
CREATE TABLE IF NOT EXISTS skills (id TEXT PRIMARY KEY, name TEXT, description TEXT, content TEXT, bots TEXT,
    builtin INTEGER, file_hash TEXT, edited INTEGER, updated_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT, picture TEXT, refresh_token TEXT, scope TEXT,
    created_at DOUBLE PRECISION, last_login DOUBLE PRECISION);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_email TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS conversations_user_idx ON conversations (user_email, updated_at);
CREATE TABLE IF NOT EXISTS conversation_sheets (conversation_id TEXT, sheet_id TEXT, name TEXT,
    added_at DOUBLE PRECISION, PRIMARY KEY (conversation_id, sheet_id));
ALTER TABLE conversation_sheets ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'shared';
CREATE TABLE IF NOT EXISTS chat_files (id TEXT PRIMARY KEY, user_email TEXT NOT NULL, conversation_id TEXT NOT NULL DEFAULT '',
    name TEXT, kind TEXT, way TEXT, claude_id TEXT, expires_at DOUBLE PRECISION, thumb TEXT NOT NULL DEFAULT '',
    created_at DOUBLE PRECISION);
CREATE INDEX IF NOT EXISTS chat_files_conv_idx ON chat_files (conversation_id);
"""

APP_TABLES = {"conversations", "messages", "usage", "memory", "verified_queries", "artifacts", "reports", "watches",
              "plugins", "settings", "outbox", "feedback", "doc_files", "doc_chunks", "bots", "mcp_servers",
              "skills", "users", "runs", "eval_runs", "files", "sheet_plans", "sheet_changes", "conversation_sheets", "sheets_made",
              "drive_plans", "drive_changes", "chat_files"}

PLUGINS = [
    ("warehouse", "ERP data", "Purchase orders, invoices and parties from Decent ERP. Read only.", "Data",
     "connected", 1, ["sql_list_tables", "sql_describe", "sql_query"], []),
    ("docs", "Documents", "SOPs, policies and contracts. Every answer shows where it came from.", "Data",
     "connected", 1, ["docs_search"], []),
    ("whatsapp", "WhatsApp Business", "Reminders and alerts on the phone. Asks you before sending.", "Messaging",
     "demo", 1, ["wa_send"], ["wa_send"]),
    ("drive_edit", "Drive edit", "Lets the AI rename and move your Google Drive files, move them to Trash, and edit your own "
     "Sheets/Docs. It asks before every change and never deletes for good.", "Data", "connected", 1,
     ["mydrive_change_preview", "mydrive_change_apply", "mydrive_sheet_edit_preview", "mydrive_sheet_edit_apply"],
     ["mydrive_change_apply", "mydrive_sheet_edit_apply"]),
    ("chrome", "Chrome control", "Lets the AI open sites in your own Chrome, read them, click and type (through the BSM AI "
     "extension). It asks on every request and before every Send/Submit/Pay. Only an admin can turn it on.", "Browser",
     "connected", 0, ["chrome_start", "chrome_open", "chrome_read", "chrome_click", "chrome_type", "chrome_select",
                      "chrome_scroll", "chrome_key", "chrome_screenshot", "chrome_final_click"],
     ["chrome_start", "chrome_final_click"]),
    ("computer", "Computer control", "Staff connect their own PC and let BSM AI use its screen (mouse and keyboard), "
     "on their own PC only. Every request needs an approval card. Only an admin can turn it on.", "Computer", "connected", 0,
     [], []),
    ("phone", "Phone control", "Staff connect their own Android phone; BSM AI opens apps, chats and the call screen on it, "
     "and with the person's permission uses its screen. Every action that sends or changes something needs an approval "
     "card. Only an admin can turn it on.", "Phone", "connected", 0, [], []),
    ("database", "Company software", "FMS-BSM, visitor management and the inventory app.", "Data",
     "not_connected", 0, [], []),
    ("file_export", "Tally and Excel exports", "Files exported from Tally and other software.", "Data",
     "not_connected", 0, [], []),
    ("rest_api", "Other software", "Any software that offers an API.", "Developer",
     "not_connected", 0, [], []),
    ("email", "Gmail", "Draft and send email. Asks you before sending.", "Messaging",
     "not_connected", 0, [], []),
    ("n8n", "n8n automations", "Your existing n8n workflows.", "Developer",
     "not_connected", 0, [], []),
]


DEFAULT_BOT = "agent"
FMS_INSTRUCTIONS_2026_12_22 = """You are the FMS Bot of the FMS panel. You know the company's whole FMS (Flow Management System):
every department's systems (one Google Sheet each), their stages and doers, the scores, and who is weak or good.
- Use the FMS tools, never guesses. They give the panel's own numbers and only the departments this person may see:
  fms_systems (systems, their state, sheet, HOD / owner, stages and doers), fms_scores (score of a department, system or
  doer over 1 to 8 weeks, with each system, doer and stage inside; show='jobs' for the single jobs and their sheet rows),
  fms_weak_spots (weakest systems and stages, weakest and best doers, department-wise), fms_scoring (the formula, the
  settings and a system's own skill), fms_sheet_rows (a sheet's live rows with each cell's value and formula).
- "Which formula is where": fms_sheet_rows on one or two data rows shows each column's formula; explain it in words.
- "How is the score worked out": fms_scoring, then show the sum with the real numbers.
- Weak or good doers: say over which weeks, and how many jobs each had; a doer with few jobs is not yet judged.
- Answer in tables, weakest first, with the period (from - to) on top. Never invent a department, system or doer.
- Reminder to late doers: a ready message for each doer and HOD is on the panel's Reminders tab (people with FMS edit); a
  person opens it in WhatsApp and presses Send. You may write a message here to copy. Use send_whatsapp only if you have
  that tool (the person's own phone). Never say a message was sent when it was not.
- Filling an Actual date or remark in a sheet: sheet_edit_preview (sheet name, row, column), then its plan_id to
  sheet_edit_apply.
- A past week's score moves when late jobs get done; at_week_close is the score saved when that week ended. Say which
  one you give."""
# Since 2026-12-24 the bot reads every tab of a system's sheet; then it also got tools that find and correct what is wrong.
FMS_INSTRUCTIONS_2026_12_24 = FMS_INSTRUCTIONS_2026_12_22.replace("""fms_sheet_rows (a sheet's live rows with each cell's value and formula).
""", """fms_sheet_tab (any tab of a system's sheet), fms_sheet_rows (live rows with each
  cell's value and formula, of any tab).
- Asked about a sheet or one of its tabs: fms_sheet_tab, also when the system's setup is pending. Without a tab name it
  lists all tabs; then open the one that fits. Tab named but not the system: fms_systems with the tab name as query. Say
  which tab the answer is from. Every total or count comes from its sum_columns / group_by, never from adding rows up.
""")
FMS_INSTRUCTIONS_2026_12_24_FIX = FMS_INSTRUCTIONS_2026_12_24.replace("""- Filling an Actual date or remark in a sheet: sheet_edit_preview (sheet name, row, column), then its plan_id to
  sheet_edit_apply.
""", """- "What is wrong in this sheet": fms_problems, with the system for its single cells. Say what each fault does to the score.
- Changing cells of an FMS sheet (an Actual date, a remark, a mistyped date, a broken formula), any tab: fms_fix_preview
  (sheet row numbers, column letters), then its plan_id to fms_fix_apply; the person approves the card. Doers fill Actual and
  Status only. Never type over a formula; a broken one is copied from a row where it works (same_as_row). When the right date
  is not certain from the row, ask; never guess one. Tell them what the card warns about.
- Changing a sheet that is not an FMS system's: sheet_edit_preview, then its plan_id to sheet_edit_apply.
""")
# Since 2026-12-25 it also asks people what a sheet leaves unclear, and saves their answers.
FMS_INSTRUCTIONS_2026_12_25 = FMS_INSTRUCTIONS_2026_12_24_FIX + """
- What a sheet leaves unclear (which column is Plan or Actual, who the doer is, which condition brings another doer, what the Plan
  date is counted from): never guess, fms_questions has the open questions. Asked to set up or go through a system's questions: take
  one stage at a time, doubtful ones first, say your guess and why you doubt it, and ask in the person's own language. Save what they
  said with fms_answer; the person approves the card. Then go on with the next stage until none is open or they stop."""
# Since 2026-12-28 BSM AI reads every tab of every sheet once a day and keeps what it understood.
FMS_INSTRUCTIONS = FMS_INSTRUCTIONS_2026_12_25 + """
- fms_sheet_map knows every tab, column and formula of every sheet: start there when asked what a sheet or tab is for, how a column
  is worked out, where some data stands (find looks through all sheets), who is on a list of doers, or what else changes when a tab
  changes (used_by). Explain a formula in plain words with the headings. Its counts are from the last daily reading; take single rows,
  totals and today's values from fms_sheet_tab / fms_sheet_rows."""
FMS_INSTRUCTIONS_2026_12_21 = FMS_INSTRUCTIONS_2026_12_22.split("- Reminder to late doers:")[0] + """- Reminder to late doers: the WhatsApp tool (with approval). Filling an Actual date or remark in a sheet:
  sheet_edit_preview (sheet name, row, column), then its plan_id to sheet_edit_apply."""
PREVIOUS_FMS_INSTRUCTIONS = """Tum FMS Bot ho. Kaam: company ka FMS (Flow Management System) dekhna: kaunsa order kis step pe hai,
kaunsa doer late hai, kisko follow-up chahiye.
- FMS data pehle Google Sheet wali tables (sheet_*) se lo. Wo na hon to warehouse ki fms_tasks table (sample data).
- Columns ke asli sheet naam neeche 'Google Sheet tables' mein diye hain. Planned/Actual jaise columns se pending nikaalo:
  planned date aaj se pehle aur actual khaali = late. Late din = CURRENT_DATE - planned.
- Escalation: 1 din late doer ko, 2 din HOD ko, 3+ din owner ki summary mein.
- Jawab doer-wise ya HOD-wise table mein, sabse zyada late pehle.
- Reminder bhejna ho to WhatsApp tool (approval ke saath). Sheet mein actual date ya remark bharna ho to
  sheet_edit_preview (sheet ka naam, kaunsi row, kaunsa column), phir uska plan_id sheet_edit_apply ko."""
# What the FMS bot was told before (the FMS tools; sheet edits' own tools); replaced at start-up unless someone edited it.
OLD_FMS_INSTRUCTIONS = """Tum FMS Bot ho. Kaam: company ka FMS (Flow Management System) dekhna: kaunsa order kis step pe hai,
kaunsa doer late hai, kisko follow-up chahiye.
- FMS data pehle Google Sheet wali tables (sheet_*) se lo. Wo na hon to warehouse ki fms_tasks table (sample data).
- Columns ke asli sheet naam neeche 'Google Sheet tables' mein diye hain. Planned/Actual jaise columns se pending nikaalo:
  planned date aaj se pehle aur actual khaali = late. Late din = CURRENT_DATE - planned.
- Escalation: 1 din late doer ko, 2 din HOD ko, 3+ din owner ki summary mein.
- Jawab doer-wise ya HOD-wise table mein, sabse zyada late pehle.
- Reminder bhejna ho to WhatsApp tool (approval ke saath). Sheet mein actual date ya remark bharna ho to
  gdrive__sheet_update_cells; pehle sql se sheet_row confirm karo, phir range '<tab>!<col><sheet_row>'."""

# Built-in bots' description and starter questions. OLD_BOT_TEXT is what earlier versions seeded: a bot still
# showing it is updated at start; one an admin edited keeps its text.
BOT_TEXT = {
    DEFAULT_BOT: ("Everything: ERP data, documents, Google Drive, WhatsApp.",
                  ["Split PO lines into quotation, rate-list and direct PO routes",
                   "Parties outstanding for more than 90 days", "What is the approval limit in the purchase policy?"]),
    "fms": ("Everything in FMS: systems, scores, weak and good doers, formulas, late jobs and reminders.",
            ["Which doers are weakest in each department?", "Which system is weakest this month?",
             "How is the FMS score worked out?", "Which jobs are late right now?"]),
}
OLD_BOT_TEXT = {
    DEFAULT_BOT: ("Sab kuch: ERP data, documents, Google Drive, WhatsApp.",),
    "fms": ("FMS sheet: pending steps, late doers, follow-up aur reminder.",
            "FMS sheet: pending steps, late doers, follow-ups and reminders."),
}

BOTS = [
    (DEFAULT_BOT, "BSM Agent", BOT_TEXT[DEFAULT_BOT][0], "#d9a441", "", None, "auto", BOT_TEXT[DEFAULT_BOT][1]),
    ("fms", "FMS Bot", BOT_TEXT["fms"][0], "#4fb3a9", FMS_INSTRUCTIONS,
     ["warehouse", "docs", "whatsapp", "mcp_gdrive"], "auto", BOT_TEXT["fms"][1]),
]


def init() -> None:
    db.APP_TABLES.update(APP_TABLES)
    with db.connection() as con:
        con.execute(SCHEMA)
        for p in PLUGINS:
            con.execute(
                "INSERT INTO plugins VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, description=EXCLUDED.description",
                (p[0], p[1], p[2], p[3], p[4], p[5], json.dumps(p[6]), json.dumps(p[7]), "{}"),
            )
        con.execute("DELETE FROM plugins WHERE id = 'google_sheets'")  # replaced by the Google Drive MCP server
        for b in BOTS:
            con.execute("INSERT INTO bots VALUES (%s,%s,%s,%s,%s,%s,%s,%s,1,%s) ON CONFLICT (id) DO NOTHING",
                        (b[0], b[1], b[2], b[3], b[4], None if b[5] is None else json.dumps(b[5]), b[6],
                         json.dumps(b[7]), time.time()))
        for bot_id, (desc, starters) in BOT_TEXT.items():
            con.execute("UPDATE bots SET description=%s, starters=%s WHERE id=%s AND description = ANY(%s)",
                        (desc, json.dumps(starters), bot_id, list(OLD_BOT_TEXT[bot_id])))
        con.execute("UPDATE bots SET instructions=%s WHERE id='fms' AND instructions = ANY(%s)",
                    (FMS_INSTRUCTIONS, [OLD_FMS_INSTRUCTIONS, PREVIOUS_FMS_INSTRUCTIONS, FMS_INSTRUCTIONS_2026_12_21,
                                         FMS_INSTRUCTIONS_2026_12_22, FMS_INSTRUCTIONS_2026_12_24, FMS_INSTRUCTIONS_2026_12_24_FIX,
                                         FMS_INSTRUCTIONS_2026_12_25]))
        _seed_skills(con)
        if con.execute("SELECT 1 FROM reports LIMIT 1").fetchone():
            return
        now = time.time()
        con.execute("INSERT INTO reports VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "Pending FMS tasks every morning", "Which FMS tasks are pending?", "Daily 09:00",
                     "WhatsApp (owner)", 1, None, None))
        con.execute("INSERT INTO reports VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "Weekly overdue parties", "Parties outstanding for more than 90 days", "Mon 10:00",
                     "Email (accounts)", 1, None, None))
        con.execute("INSERT INTO watches VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "More than 25 pending FMS tasks",
                     "SELECT COUNT(*) FROM fms_tasks WHERE actual_date IS NULL AND planned_date < CURRENT_DATE",
                     ">", 25, "WhatsApp (owner)", 1, None, None))
        con.execute("INSERT INTO watches VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (_id(), "More than 100 direct PO lines",
                     "SELECT COUNT(*) FROM po_lines WHERE quotation_no IS NULL AND indent_no IS NULL AND rate_list_id IS NULL",
                     ">", 100, "WhatsApp (purchase head)", 1, None, None))
        con.execute("INSERT INTO memory VALUES (%s,%s,%s)", (_id(), "Show numbers in lakh/crore.", now))
        con.execute("INSERT INTO memory VALUES (%s,%s,%s)", (_id(), "My company is BHASKAR SILK MILLS.", now))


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


# ---- bots -----------------------------------------------------------------

def _bot(r: dict) -> dict:
    return {**r, "plugins": None if r["plugins"] is None else json.loads(r["plugins"]),
            "starters": json.loads(r["starters"] or "[]"), "builtin": bool(r["builtin"])}


def bots() -> list[dict]:
    return [_bot(r) for r in rows("SELECT * FROM bots ORDER BY builtin DESC, created_at")]


def get_bot(bot_id: str | None) -> dict:
    r = rows("SELECT * FROM bots WHERE id=%s", (bot_id or DEFAULT_BOT,)) or rows(
        "SELECT * FROM bots WHERE id=%s", (DEFAULT_BOT,))
    return _bot(r[0])


# ---- skills ---------------------------------------------------------------
# A skill is a written procedure ("kaam ka tareeka"). The agent sees each skill's name and one-line
# description in its prompt and reads the full text with the skill_read tool when a question needs it,
# so it works the same with every model provider. Built-in skills live in apps/api/skills/*.md (git);
# a copy edited in the app is kept, an unedited copy follows the file.

def parse_skill_file(text: str) -> dict:
    meta, body = {}, text
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text.replace("\r\n", "\n"), re.S)
    if m:
        body = m.group(2)
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    bots_ = meta.get("bots", "all")
    return {"name": meta.get("name", ""), "description": meta.get("description", ""), "content": body.strip(),
            "bots": None if bots_ in ("", "all") else [b.strip() for b in bots_.split(",") if b.strip()]}


def _seed_skills(con) -> None:
    if not SKILLS_DIR.is_dir():
        return
    for f in sorted(SKILLS_DIR.glob("*.md")):
        raw = f.read_text(encoding="utf-8")
        h = hashlib.sha256(raw.encode()).hexdigest()[:16]
        sk = parse_skill_file(raw)
        bots_ = None if sk["bots"] is None else json.dumps(sk["bots"])
        cur = con.execute("SELECT file_hash, edited FROM skills WHERE id=%s", (f.stem,)).fetchone()
        if cur is None:
            con.execute("INSERT INTO skills VALUES (%s,%s,%s,%s,%s,1,%s,0,%s)",
                        (f.stem, sk["name"] or f.stem, sk["description"], sk["content"], bots_, h, time.time()))
        elif not cur["edited"] and cur["file_hash"] != h:
            con.execute("UPDATE skills SET name=%s, description=%s, content=%s, bots=%s, file_hash=%s, updated_at=%s "
                        "WHERE id=%s", (sk["name"] or f.stem, sk["description"], sk["content"], bots_, h, time.time(), f.stem))


def _skill(r: dict) -> dict:
    return {**r, "bots": None if r["bots"] is None else json.loads(r["bots"]), "builtin": bool(r["builtin"]),
            "edited": bool(r["edited"])}


def skills() -> list[dict]:
    return [_skill(r) for r in rows("SELECT * FROM skills ORDER BY builtin DESC, name")]


def get_skill(skill_id: str) -> dict | None:
    r = rows("SELECT * FROM skills WHERE id=%s", (skill_id,))
    return _skill(r[0]) if r else None


def skills_for_bot(bot_id: str) -> list[dict]:
    return [s for s in skills() if s["bots"] is None or bot_id in s["bots"]]


def reset_skill(skill_id: str) -> dict | None:
    """Put a built-in skill back to its file version."""
    execute("UPDATE skills SET edited=0, file_hash='' WHERE id=%s AND builtin=1", (skill_id,))
    with db.connection() as con:
        _seed_skills(con)
    return get_skill(skill_id)


# ---- conversations --------------------------------------------------------

def owns_conversation(conv_id: str, user_email: str) -> bool:
    """Each person sees only their own chats; password logins share the "" bucket as before."""
    return bool(rows("SELECT 1 FROM conversations WHERE id=%s AND user_email=%s", (conv_id, user_email)))


def ensure_conversation(conv_id: str | None, first_message: str, bot_id: str | None = None,
                        user_email: str = "") -> tuple[str, str]:
    """Returns (conversation id, bot id). An existing chat keeps the bot it started with.
    A chat id that belongs to someone else is never reused: a new chat starts instead."""
    now = time.time()
    if conv_id:
        found = rows("SELECT bot_id, user_email FROM conversations WHERE id=%s", (conv_id,))
        if found and found[0]["user_email"] == user_email:
            execute("UPDATE conversations SET updated_at=%s WHERE id=%s", (now, conv_id))
            return conv_id, found[0]["bot_id"] or DEFAULT_BOT
        if found:
            conv_id = None
    conv_id = conv_id or _id()
    bot_id = get_bot(bot_id)["id"]
    title = first_message.strip().replace("\n", " ")[:70]
    execute("INSERT INTO conversations (id, title, created_at, updated_at, bot_id, user_email) VALUES (%s,%s,%s,%s,%s,%s)",
            (conv_id, title, now, now, bot_id, user_email))
    return conv_id, bot_id


def messages(conv_id: str) -> list[dict]:
    """A chat's messages in the order they were saved."""
    return rows("SELECT * FROM messages WHERE conversation_id=%s ORDER BY created_at, seq", (conv_id,))


def add_message(conv_id: str, role: str, content: str, meta: dict | None = None) -> str:
    mid = _id()
    execute("INSERT INTO messages VALUES (%s,%s,%s,%s,%s,%s)", (mid, conv_id, role, content, json.dumps(meta or {}), time.time()))
    return mid


def record_usage(conv_id: str | None, model: str, provider: str, purpose: str, u, cost: float) -> None:
    execute(
        "INSERT INTO usage(ts, conversation_id, model, provider, purpose, input_tokens, output_tokens, cache_read_tokens,"
        " cache_write_tokens, cache_write_1h_tokens, cost_inr) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (time.time(), conv_id, model, provider, purpose, u.input_tokens, u.output_tokens, u.cache_read_tokens,
         u.cache_write_tokens, u.cache_write_1h_tokens, cost),
    )


def month_start() -> float:
    return time.mktime(time.localtime()[:2] + (1, 0, 0, 0, 0, 0, -1))


def month_spend_inr() -> float:
    r = rows("SELECT COALESCE(SUM(cost_inr),0) AS s FROM usage WHERE ts >= %s", (month_start(),))
    return float(r[0]["s"])


def memory_texts() -> list[str]:
    return [r["text"] for r in rows("SELECT text FROM memory ORDER BY created_at")]


def verified_queries() -> list[dict]:
    return rows("SELECT question, sql FROM verified_queries ORDER BY created_at DESC LIMIT 20")
