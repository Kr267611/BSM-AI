"""Automatic checks on an answer. Used twice: on every live run (as warning flags in the run log)
and by the evals (as pass/fail). No model is involved: they are plain rules, so they are cheap and
never change their mind.

- numbers_not_in_data: amounts in the answer that no tool returned (a made-up or mis-added number)
- gave_up: "data mein nahi hai" style answers
- english_reply: a long English answer to a question asked in Hindi or Hinglish (answers follow the asker's language)
"""

import json
import re

# An amount: 1,23,456.78 / 123456 / 59.11 cr / ₹5,911 lakh
_NUM = re.compile(r"(?<![\w.])(?:₹\s?|rs\.?\s?)?(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(crore|cr|lakh|lac|lakhs|k|%)?(?![\w])",
                  re.IGNORECASE)
_SCALE = {"crore": 1e7, "cr": 1e7, "lakh": 1e5, "lac": 1e5, "lakhs": 1e5, "k": 1e3}
MIN_AMOUNT = 1000          # smaller numbers are usually counts, days or row numbers
TOLERANCE = 0.006          # 0.6%: "59.11 cr" for 591,116,695 is fine, a different total is not

GAVE_UP = re.compile(
    r"data mein nahi|data me nahi|nahi mil(a|i|e)\b|not available in the data|isn.?t available|is not available|"
    r"no data (is )?available|could not find|couldn.?t find|i don.?t have (access|the data)|koi data nahi",
    re.IGNORECASE)
_HINGLISH = {"hai", "hain", "ka", "ki", "ke", "ko", "mein", "me", "nahi", "aur", "se", "ye", "yeh", "wo", "kya",
             "kaun", "kitna", "kitne", "tha", "thi", "hua", "hui", "karo", "kar", "diya", "liye", "sabse", "jo",
             "par", "pe", "abhi", "bhi", "ho", "gaya", "gayi", "wala", "wali", "wale", "dekho", "batao", "sab"}


def _value(num: str, unit: str | None) -> float | None:
    try:
        v = float(num.replace(",", ""))
    except ValueError:
        return None
    return v * _SCALE.get((unit or "").lower(), 1.0)


def amounts(text: str) -> list[tuple[str, float]]:
    """(as written, value) for every amount-sized number in the text. Years and percentages are skipped."""
    out = []
    for m in _NUM.finditer(text or ""):
        num, unit = m.group(1), m.group(2)
        if unit == "%":
            continue
        v = _value(num, unit)
        if v is None:
            continue
        if not unit and "," not in num and 1900 <= v <= 2100:
            continue  # a year
        if abs(v) >= MIN_AMOUNT:
            out.append((m.group(0).strip(), v))
    return out


def _all_numbers(data) -> list[float]:
    text = data if isinstance(data, str) else json.dumps(data, default=str, ensure_ascii=False)
    nums = []
    for m in re.finditer(r"-?\d[\d,]*(?:\.\d+)?", text):
        try:
            nums.append(abs(float(m.group(0).replace(",", ""))))
        except ValueError:
            pass
    return nums


def _column_sums(data) -> list[float]:
    """Totals of each numeric column in table results ({columns, rows}): the model often adds them up."""
    out = []
    if isinstance(data, dict):
        rows = data.get("rows")
        if isinstance(rows, list) and rows and all(isinstance(r, (list, tuple)) for r in rows):
            for col in zip(*rows):
                vals = [float(v) for v in col if isinstance(v, (int, float)) and not isinstance(v, bool)]
                if len(vals) > 1:
                    out.append(abs(sum(vals)))
        for v in data.values():
            out += _column_sums(v)
    elif isinstance(data, list):
        for v in data:
            out += _column_sums(v)
    return out


def numbers_not_in_data(answer: str, tool_outputs: list, question: str = "") -> list[str]:
    """Amounts in the answer that match no number the tools returned (or the user wrote).
    An amount counts as found when its value matches (so 59.11 cr matches 591116695), when the number as
    written matches (1,320.21 lakh from a value_lakh column), or when it is the total of a result column."""
    text = json.dumps(tool_outputs, default=str, ensure_ascii=False)
    known = (_all_numbers(text) + [v for _, v in amounts(text)] + _column_sums(tool_outputs)
             + [v for _, v in amounts(question)] + _all_numbers(question))

    def found(x: float) -> bool:
        return any(abs(x - k) <= max(TOLERANCE * k, 0.51) for k in known if k)

    missing = []
    for written, v in amounts(answer):
        raw = re.search(r"\d[\d,]*(?:\.\d+)?", written)
        raw_v = float(raw.group(0).replace(",", "")) if raw else None
        if not found(abs(v)) and not (raw_v and found(raw_v)):
            missing.append(written)
    return list(dict.fromkeys(missing))


def gave_up(answer: str) -> bool:
    """A short 'not there' answer. A longer one that says what was searched and offers close matches is fine."""
    return bool(GAVE_UP.search(answer or "")) and len((answer or "").split()) < 30


def english_reply(answer: str) -> bool:
    words = re.findall(r"[a-zA-Zऀ-ॿ]+", re.sub(r"`[^`]*`|\|[^\n]*\|", " ", answer or ""))
    if len(words) < 12:
        return False
    if re.search(r"[ऀ-ॿ]", answer):
        return False  # Devanagari
    return not any(w.lower() in _HINGLISH for w in words)


def hindi_question(question: str) -> bool:
    """Asked in Hindi (Devanagari) or Hinglish (Roman Hindi)."""
    if re.search(r"[ऀ-ॿ]", question or ""):
        return True
    return any(w.lower() in _HINGLISH for w in re.findall(r"[a-zA-Z]+", question or ""))


def flags(answer: str, tool_outputs: list, question: str = "", tool_errors: int = 0) -> list[str]:
    out = []
    bad = numbers_not_in_data(answer, tool_outputs, question)
    if bad:
        out.append("numbers_not_in_data: " + ", ".join(bad[:5]))
    if gave_up(answer):
        out.append("gave_up")
    if english_reply(answer) and hindi_question(question):
        out.append("english_reply")
    if tool_errors:
        out.append(f"tool_errors: {tool_errors}")
    return out
