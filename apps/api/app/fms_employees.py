"""The company's employee list, and which employee a doer of the FMS sheets is. Pure: no database, no Google.

A sheet names a person in many ways: "RAMESHBHAI", "Ramesh Sir", "PC - Ramesh". `called` says whom a text names, `match` which
employee that is, `names` under which one name all the ways to write a person are shown and scored.
Nobody is guessed. A name alone is never enough, also not when one employee only has it: the doer may be missing in the list. An
employee is taken only when something else fits too: the department, the title "Master", or the same name in another
department. Everything else is left to a person, with the employees it may be.
"""

import csv
import io
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from itertools import zip_longest

MAX_BYTES = 5_000_000
MAX_UNPACKED = 80_000_000  # an Excel file is a zip: a small one can unpack to gigabytes
MAX_ROWS = 20_000
HEAD_ROWS = 20    # the headings are looked for in the first rows
MAX_PROBLEMS = 50
MAX_OPTIONS = 6
COUNTRY = "91"
TEAM_NAMES = 3    # so many doers of a department who can only be people of one team show that the team works for it
SAME_START = 5    # "Maintainance" and "MAINTENANCE DYEING": letters at the start that make two names of a department one
NEARLY = 5        # letters a name needs before one wrong letter still suggests it

HEADINGS = {"code": ("code", "empcode", "employeecode", "employeeid", "empid", "employeeno", "empno", "id"),
            "name": ("fullname", "employeename", "empname", "name"),
            "team": ("subdepartment", "subdept", "department", "dept"),
            "division": ("division",), "designation": ("designation", "post", "jobtitle")}
PHONE = re.compile(r"mobile|phone|whatsapp|contact")


@dataclass(frozen=True)
class Employee:
    code: str
    name: str
    team: str         # the sub-department
    division: str
    designation: str
    phone: str        # as WhatsApp wants it, "" when none


def phone(raw: str) -> str:
    """Digits as WhatsApp wants them (country code first), "" for empty. ValueError when it can't be a number."""
    text = str(raw or "").strip()
    if not text:
        return ""
    text = re.sub(r"\.0+$", "", text)  # a number column copied as decimals
    digits = re.sub(r"[\s().+-]", "", text)
    if digits.isdecimal() and digits.isascii():
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10:
            return COUNTRY + digits
        if digits.startswith(COUNTRY):
            if len(digits) == 12:
                return digits
        elif text.startswith("+") and 11 <= len(digits) <= 15 and not digits.startswith("0"):
            return digits  # without the plus it is more likely a mistyped number, and would reach a stranger
    raise ValueError(f"'{text[:30]}' is not a phone number. Give 10 digits, or + and the number with its country code.")


# ---- the file -------------------------------------------------------------------------------------------------

def _text(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str("" if v is None else v).split())


def _columns(row: list) -> dict:
    heads = {i: re.sub(r"[^a-z]", "", _text(v).casefold()) for i, v in enumerate(row)}
    out = {}
    for what, words in HEADINGS.items():
        for w in words:
            if (c := next((i for i, h in heads.items() if h == w), None)) is not None:
                out[what] = c
                break
    return {**out, "phones": [i for i, h in heads.items() if PHONE.search(h)]}


def _head(rows: list[list]) -> tuple[int, dict] | None:
    for i, row in enumerate(rows[:HEAD_ROWS]):
        if {"code", "name"} <= (cols := _columns(row)).keys():
            return i, cols
    return None


def read(rows: list[list]) -> dict:
    """{"employees", "problems": [{"line", "name", "reason"}]} of a sheet's rows. ValueError: no employees in them.
    Only what the app needs is taken: not the birth date, for example."""
    if not (found := _head(rows)):
        raise ValueError("No employee list found. The first row needs the headings Code and Full name (also useful: Division, Sub department, "
                         "Designation, Mobile).")
    at, cols = found
    if len(rows) - at > MAX_ROWS:
        raise ValueError(f"The list has more than {MAX_ROWS} rows")
    people, problems = {}, []

    def cell(row: list, what: str) -> str:
        return _text(row[cols[what]])[:80] if what in cols and cols[what] < len(row) else ""
    for line, row in enumerate(rows[at + 1:], at + 2):
        code, name, number, wrong = cell(row, "code")[:30], cell(row, "name"), "", ""
        if not code and not name:
            continue
        for c in cols["phones"]:
            try:
                number = number or phone(_text(row[c]) if c < len(row) else "")
            except ValueError as e:
                wrong = wrong or str(e)
        reason = "The name is missing" if not name else "The code is missing" if not code else \
            f"The code {code} is already used by {people[code.casefold()].name}" if code.casefold() in people else ""
        if reason or wrong and not number:
            problems.append({"line": line, "name": name, "reason": reason or wrong})
        if not reason:
            people[code.casefold()] = Employee(code, name, cell(row, "team"), cell(row, "division"), cell(row, "designation"), number)
    if not people:
        raise ValueError("The list has headings, but no employee with a code and a name")
    return {"employees": list(people.values()), "problems": problems[:MAX_PROBLEMS]}


def _workbook(data: bytes) -> list[list]:
    """The rows of the first tab with an employee list, or of the first tab."""
    from openpyxl import load_workbook
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ValueError("The file is too large")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        tabs = []
        for tab in book.worksheets:
            tabs.append([list(r) for _, r in zip(range(MAX_ROWS + HEAD_ROWS), tab.iter_rows(values_only=True))])
            if _head(tabs[-1]):
                return tabs[-1]
        return tabs[0] if tabs else []
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001 - a broken file fails in many ways, all of them mean this
        raise ValueError("This file does not open as an Excel file. Save it as .xlsx and try again.") from e


def read_file(name: str, data: bytes) -> dict:
    """`read` of an uploaded .xlsx or .csv file."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"The file is larger than {MAX_BYTES // 1_000_000} MB")
    if name.casefold().endswith(".xlsx"):
        return read(_workbook(data))
    if name.casefold().endswith(".csv"):
        return read(list(csv.reader(io.StringIO(data.decode("utf-8-sig", "replace")))))
    raise ValueError("Give the employee list as an Excel file (.xlsx) or a CSV file")


# ---- whom a text in a sheet names --------------------------------------------------------------------------------

PERSON, ROLE, SEVERAL = "person", "role", "several"
POLITE = {"bhai", "bhaiya", "ji", "sir", "madam", "mam", "maam", "ben", "didi", "shri", "shree", "smt", "mr", "mrs", "ms", "miss", "dr", "er", "ca",
          "saheb", "sahab"}
ROLES = set("""hod pc ea md ceo cfo gm agm crm crr crc hr mis qc qa it owner manager head incharge charge supervisor team dept deptt department staff store
    stores account accounts accountant admin maint maintenance operator executive coordinator cordinator process doer office party vendor customer
    security all recruiter requestor requester person persons responsible accountable concerned action done by update updated assistant asst unassigned none
    nobody nil na tbd report book entry market marketing sales purchase production dispatch quality checker guard driver employee worker user
    director company group self and or of the in an a no name""".split())
TEAMS = {"hr": "hr", "mis": "mis", "qc": "qc", "qa": "qa", "store": "store", "stores": "store", "account": "account", "accounts": "account", "accountant": "account",
         "admin": "admin", "maint": "maint", "maintenance": "maint", "purchase": "purchase", "dispatch": "dispatch"}
PARTIES = re.compile(r"\s(?:or|and|ya|aur)\s|[/&+,]", re.I)       # "Asha / Ramesh"
LABELS = re.compile(r"\bdone\s+by\b|[-–—()\[\]{}:;_]", re.I)       # "PC - Asha", "HR HEAD (Asha)"
SHORT = 3  # letters of a label nobody listed: "LMN - Asha"


@dataclass(frozen=True)
class Called:
    kind: str
    words: tuple[str, ...] = ()  # the name by its sound: "Balveer" and "Balvir" are one
    number: str = ""             # "Nitin2" is not "Nitin"
    master: bool = False         # "Suresh Master" is not "Suresh"
    team: str = ""               # another department named beside it: "Asha (Accounts)" in MDO
    raw: tuple[str, ...] = field(default=(), compare=False)
    plain: bool = field(default=False, compare=False)        # nothing but the name and a polite word
    parties: tuple = field(default=(), compare=False)


def _sound(word: str) -> str:
    w = word.replace("chh", "ch").replace("ph", "f")
    w = re.sub(r"(?<=[bcdgjkst])h", "", w)
    for a, b in (("ee", "i"), ("oo", "u"), ("w", "v"), ("z", "j"), ("q", "k"), ("x", "ks")):
        w = w.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"y$", "i", w))


def _bare(word: str) -> str:
    return re.sub(r"(?<=[a-z]{3})(?:bhai|ben)$", "", word)


def _name_words(text: str) -> list[str]:
    return [_bare(t) for t in re.findall(r"[a-z]+", text.casefold()) if t not in POLITE]


def _department(word: str, departments: list[str]) -> str | None:
    """The first of these departments that a word names, also cut short: "MAINT" is Maintenance."""
    for name in departments:
        if any(len(d) >= 4 and len(word) >= 4 and (d.startswith(word) or word.startswith(d)) or d == word for d in re.findall(r"[a-z]+", name.casefold())):
            return name
    return None


def _party(text: str, departments: list[str]) -> list[Called]:
    """The people one part of a cell names, each with its label taken off."""
    out, labels, team = [], 0, ""
    for part in LABELS.split(text):
        words = [w for w in _name_words(part) if w != "master"]
        named = []
        for w in words:
            if (place := _department(w, departments)) or w in ROLES:
                labels += 1
                if place != departments[0] if place else w in TEAMS:
                    team = team or TEAMS.get(w, w)
            else:
                named.append(w)
        if named:
            out.append(Called(PERSON, tuple(_sound(w) for w in named), "".join(re.findall(r"\d+", part)), bool(re.search(r"\bmaster\b", part, re.I)),
                              raw=tuple(named)))
    if len(out) > 1 and (longer := [c for c in out if len("".join(c.raw)) > SHORT]):
        labels += len(out) - len(longer)
        out = longer
    return [replace(c, team=team, plain=not labels) for c in dict.fromkeys(out)]


def called(text: str, departments: Iterable[str] = ()) -> Called:
    """Whom a doer's name in a sheet stands for. Two texts that are equal here name one person of a department. `departments`: the names
    of its own department, then of the others."""
    parts = [p for p in PARTIES.split(str(text or "")) if re.search(r"[^\W\d_]", p)]
    people = [_party(p, list(departments) or [""]) for p in parts]
    every = tuple(dict.fromkeys(c for some in people for c in some))
    if not every:
        return Called(ROLE)
    if len(every) == 1 and all(people):
        return every[0]
    return Called(SEVERAL, parties=every)


# ---- which employee that is ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Doer:
    department: str  # its id
    name: str
    jobs: int
    told: str | None = None  # the employee a person picked: a code, "" = nobody of the list; None: nobody was asked
    alone: bool = False      # a person said that this is not the one of the same name


@dataclass(frozen=True)
class Found:
    code: str            # "" = not known
    kind: str            # PERSON, ROLE, SEVERAL
    options: list[str]   # the codes it may be, the likeliest first
    told: bool = False   # a person said so, of this text or of the same name in the department


MASTER = re.compile(r"(?<!asst )(?<!asst\. )(?<!assistant )\bmaster\b", re.I)
SENIOR = re.compile(r"\b(?:director|manager|head|owner|chairman|president)\b", re.I)


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _is_part(department: str, team: str) -> bool:
    """Whether a team of the employee list is this FMS department by its name: "MIS" and "M.I.S"."""
    t = _letters(team)
    for d in {_letters(department), *(_letters(w) for w in re.split(r"[^\w.]+", department))}:
        same = next((i for i, (a, b) in enumerate(zip(d, t)) if a != b), min(len(d), len(t)))
        if d and (d == t or same >= SAME_START):
            return True
    return False


def _nearly(a: str, b: str) -> bool:
    """One letter more, less, other, or two swapped."""
    if min(len(a), len(b)) < NEARLY or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        off = [i for i in range(len(a)) if a[i] != b[i]]
        return len(off) == 1 or len(off) == 2 and off[1] == off[0] + 1 and a[off[0]] == b[off[1]] and a[off[1]] == b[off[0]]
    return sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) == min(len(a), len(b))


class _List:
    """The employees by the words of their names."""

    def __init__(self, employees: list[Employee]):
        self.all = employees
        self.words = {e.code: tuple(_sound(w) for w in _name_words(e.name)) for e in employees}
        self.raw = {e.code: _name_words(e.name) for e in employees}
        self.first: dict[str, list[Employee]] = defaultdict(list)
        for e in employees:
            if self.words[e.code]:
                self.first[self.words[e.code][0]].append(e)

    def fits(self, who: Called) -> list[Employee]:
        """The employees with this name: all its words, starting with the first name or the surname that the list puts first."""
        if len(who.words) == 1:
            return self.first.get(who.words[0], [])
        every = [e for w in dict.fromkeys((who.words[0], who.words[-1])) for e in self.first.get(w, [])]
        return [e for e in every if all(any(w == x or _nearly(w, x) for x in self.words[e.code]) for w in who.words)]

    def like(self, who: Called) -> list[Employee]:
        """Employees it may be when none fits: the same first name, then the word elsewhere in the name, then one spelled nearly the same."""
        return (self.first.get(who.words[0]) or [e for e in self.all if who.words[0] in self.words[e.code]]
                or [e for e in self.all if self.raw[e.code] and (_nearly(who.words[0], self.words[e.code][0]) or _nearly(who.raw[0], self.raw[e.code][0]))])


def may_be(name: str, employee: Employee) -> bool:
    """Whether a name a person typed can be this employee's: one of its words is, or nearly is, a word of the full name."""
    theirs = [_sound(w) for w in _name_words(employee.name)]
    return any(w == x or _nearly(w, x) for c in (called(name),) for one in (c.parties or (c,)) for w in one.words for x in theirs)


def match(doers: list[Doer], departments: dict[str, str], employees: list[Employee]) -> list[Found]:
    """For each doer which employee it is, when that is sure, and else whom it may be."""
    people = _List(employees)
    who = [called(d.name, order(departments, d.department)) for d in doers]
    one_word: dict[tuple[str, str], set] = defaultdict(set)
    for d, c in zip(doers, who):
        if c.kind == PERSON and len(c.words) == 1 and not c.master and not c.team and len(only := people.fits(c)) == 1 and only[0].team:
            one_word[d.department, only[0].team].add(c.words)
    learned = {k for k, names in one_word.items() if len(names) >= TEAM_NAMES}
    teams: dict[tuple, bool] = {}

    def home(d: Doer, c: Called, e: Employee) -> bool:
        """Whether this employee works where the doer does: in a team of the department, or in the one named beside the doer."""
        k = (d.department, c.team, e.team, e.division)
        if k not in teams:
            name = departments.get(d.department, "")
            teams[k] = c.team in re.findall(r"[a-z]+", e.team.casefold()) or _is_part(c.team, e.team) if c.team else \
                (d.department, e.team) in learned or _is_part(name, e.team) or _is_part(name, e.division)
        return teams[k]

    told = {(d.department, c): d.told for d, c in zip(doers, who) if d.told is not None and c.kind == PERSON and not d.alone}
    longer: dict[tuple[str, str], set[str]] = defaultdict(set)  # (department, first name): who the names of more than one word are

    def another(d: Doer, c: Called, e: Employee) -> bool:
        """"Vijay" beside "Vijay Das" in one department: they are two people, unless both are this employee."""
        return len(c.words) == 1 and not c.team and not c.master and bool(longer[d.department, c.words[0]] - {e.code})

    codes: dict[int, str | None] = {}
    for i in sorted(range(len(doers)), key=lambda i: -len(who[i].words)):
        d, c = doers[i], who[i]
        code = d.told if d.told is not None or d.alone else told.get((d.department, c))
        if code is None and c.kind == PERSON and not c.number and not d.alone:
            some = [e for e in people.fits(c) if (MASTER.search(e.designation) if c.master else home(d, c, e))]
            code = some[0].code if len(some) == 1 and not another(d, c, some[0]) else None
        if len(c.words) > 1:
            longer[d.department, c.words[0]].add(code or "")
        codes[i] = code
    known: dict[Called, set[str]] = defaultdict(set)
    for i, code in codes.items():
        if code and who[i].kind == PERSON:
            known[replace(who[i], team="")].add(code)
    out = []
    for i, (d, c) in enumerate(zip(doers, who)):
        code, said = codes[i], d.told is not None or not d.alone and (d.department, c) in told
        if code is None and c.kind == PERSON and not c.team and not d.alone and len(only := people.fits(c)) == 1 and only[0].code in known[c] and not another(d, c, only[0]):
            code = only[0].code
        likely = [] if code else [_likely(people, one, known, lambda e, one=one: home(d, one, e)) for one in c.parties or ((c,) if c.kind == PERSON else ())]
        options = [x for row in zip_longest(*likely) for x in row if x]
        out.append(Found(code or "", c.kind, list(dict.fromkeys(options))[:MAX_OPTIONS], said))
    return out


def order(departments: dict[str, str], own: str) -> list[str]:
    """The names of all departments, a doer's own first."""
    return [departments.get(own, ""), *(n for k, n in departments.items() if k != own)]


def _likely(people: _List, who: Called, known: dict, home) -> list[str]:
    """The employees this may be, the likeliest first."""
    fits = people.fits(who)
    some = [*fits, *(e for e in people.like(who) if e not in fits)]
    some.sort(key=lambda e: (e not in fits, not (who.master and MASTER.search(e.designation)), e.code not in known[replace(who, team="")],
                             not home(e), not SENIOR.search(e.designation)))
    return [e.code for e in some[:MAX_OPTIONS]]


# ---- one person, one name ------------------------------------------------------------------------------------------

def names(doers: list[Doer], employees: dict[str, Employee], before: dict[str, str], departments: Iterable[str] = ()) -> dict[str, str]:
    """The one name under which each name of a department is shown and scored. `told`: its employee's code, or "".
    One employee has one name; without an employee, only ways to write the same name are joined. `before`: the names shown until now;
    they stay, so that a person's weeks stay together."""
    groups: dict = defaultdict(list)
    departments = list(departments)
    calls = {d.name: called(d.name, departments) for d in doers}
    for d in doers:
        groups[("code", d.told.casefold()) if d.told else d.name if d.alone or calls[d.name].kind != PERSON else calls[d.name]].append(d)
    out: dict[str, str] = {}
    taken: set[str] = set()
    for key, some in sorted(groups.items(), key=lambda g: -max(d.jobs for d in g[1])):
        some = sorted(some, key=lambda d: (-d.jobs, d.name))
        employee = employees.get(some[0].told or "")
        full = employee.name.title() if employee else ""
        plain = [d.name for d in some if calls[d.name].plain]
        old = [b for d in some if (b := before.get(d.name)) and b in (*plain, full)]
        name = old[0] if old else plain[0] if plain else full or some[0].name
        if name.casefold() in taken:
            name = f"{name} ({some[0].told})" if some[0].told else some[0].name
        taken.add(name.casefold())
        out.update({d.name: name for d in some})
    return out
