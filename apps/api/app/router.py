"""Router: decides what kind of question this is, then which model answers it.

intent:  chat | data | docs | action      complex: true for long/tricky analysis
The routing policy (intent -> tier) and the tier order live in catalog.py and
are editable from the Models page.
"""

import asyncio
import json
import re
import time

from . import catalog, store
from .config import ROUTER_MODE, ROUTER_TIMEOUT
from .llm.registry import get_provider

ACTION_WORDS = {"bhejo", "send", "whatsapp", "reminder", "remind", "message", "append", "likho", "update"}
DOCS_WORDS = {"policy", "sop", "niyam", "contract", "document", "documents", "pdf", "terms", "rule", "rules"}
DATA_WORDS = {"po", "purchase", "sale", "sales", "party", "parties", "outstanding", "payment", "pending", "order",
              "orders", "kitne", "kitna", "total", "stock", "fms", "late", "doer", "invoice", "invoices", "quotation",
              "route", "routes", "value", "lines", "due", "overdue", "tasks", "task", "mis"}
COMPLEX_WORDS = {"compare", "comparison", "verify", "verification", "analysis", "analyse", "analyze", "kyun", "trend",
                 "breakdown", "reconcile", "why"}


def rules(text: str) -> dict:
    w = set(re.findall(r"[a-z0-9]+", text.lower()))
    action, docs, data = bool(w & ACTION_WORDS), bool(w & DOCS_WORDS), bool(w & DATA_WORDS)
    intent = "action" if action else "docs" if docs and not data else "data" if data else "chat"
    complex_ = len(text) > 220 or bool(w & COMPLEX_WORDS)
    return {"intent": intent, "complex": complex_, "by": "rules"}


def available(model: dict | None) -> bool:
    return bool(model and model["has_key"] and model["id"] not in store.disabled_models())


def _cheapest_real_model() -> dict | None:
    for mid in catalog.tier_candidates("fast"):
        m = catalog.find(mid)
        if available(m) and m["provider"] != "demo":
            return m
    return None


ROUTER_PROMPT = (
    "Classify the user's business question for a textile company's AI agent. "
    'Reply with JSON only: {"intent": "chat|data|docs|action", "complex": true|false}. '
    "data = numbers from ERP/FMS tables; docs = policies, SOPs, contracts; action = send WhatsApp/email or write to a sheet; "
    "chat = greeting or general talk. complex = needs multi-step analysis, comparison or verification."
)


async def classify(text: str, conv_id: str | None, chosen: bool = False) -> dict:
    """Sort the question before answering. The answer waits for this, so the AI router runs only when it can help:
    not when the person picked a model themselves, not for a short greeting, and never for more than ROUTER_TIMEOUT."""
    base = rules(text)
    if ROUTER_MODE == "rules" or chosen:
        return base
    if base["intent"] == "chat" and len(text) <= SHORT_CHAT:
        return base
    model = _cheapest_real_model()
    if not model:
        return base
    started = time.monotonic()
    try:
        res = await asyncio.wait_for(
            get_provider(model["provider"]).complete(
                model["id"], ROUTER_PROMPT, [{"role": "user", "content": text}], [], effort="low"
            ),
            timeout=ROUTER_TIMEOUT,
        )
        cost = catalog.cost_inr(model, res.usage.input_tokens, res.usage.output_tokens, res.usage.cache_read_tokens,
                                res.usage.cache_write_tokens, cache_write_1h=res.usage.cache_write_1h_tokens)
        store.record_usage(conv_id, model["id"], model["provider"], "router", res.usage, cost)
        match = re.search(r"\{.*\}", res.text, re.S)
        data = json.loads(match.group(0)) if match else {}
        if data.get("intent") in {"chat", "data", "docs", "action"}:
            return {"intent": data["intent"], "complex": bool(data.get("complex")), "by": model["label"], "cost_inr": cost,
                    "seconds": round(time.monotonic() - started, 1)}
    except Exception:  # slow or failing router must never block the answer; fall back to rules
        pass
    return base


# Greetings and small talk this short ("hyy", "or bhai kya haal") never need a model to sort them.
SHORT_CHAT = 40


def next_model(route: dict, tried: set[str], claude_only: bool = False) -> dict | None:
    """The model to switch to when the current one fails: same tier order as pick_model, skipping tried ones."""
    policy = store.routing_policy()
    tier = policy["complex"] if route.get("complex") else policy.get(route["intent"], "main")
    for t in [tier, "main", "fast", "power"]:
        for mid in catalog.tier_candidates(t):
            m = catalog.find(mid)
            if available(m) and m["id"] not in tried and m["provider"] != "demo" and _fits(m, claude_only):
                return m
    return None


def _fits(m: dict, claude_only: bool) -> bool:
    return m["provider"] == "anthropic" or not claude_only


def pick_model(choice: str, route: dict, claude_only: bool = False) -> tuple[dict, str]:
    """claude_only: the question has files, which only Claude models get. Without one the demo model comes back."""
    if choice and choice != "auto":
        m = catalog.find(choice)
        if available(m) and _fits(m, claude_only):
            return m, "your choice"
        reason_prefix = (f"files are read by Claude models only, not {m['label']}: " if available(m) else
                         f"{choice} not available (check its key or switch), so auto: ")
    else:
        reason_prefix = ""

    policy = store.routing_policy()
    tier = policy["complex"] if route.get("complex") else policy.get(route["intent"], "main")
    for t in [tier, "main", "fast", "power"]:
        for mid in catalog.tier_candidates(t):
            m = catalog.find(mid)
            if available(m) and _fits(m, claude_only):
                kind = "hard question" if route.get("complex") else route["intent"]
                return m, f"{reason_prefix}{kind} → {t} tier"
    return catalog.find("demo"), f"{reason_prefix}no API key set, Demo mode"
