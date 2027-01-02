"""A contact's name: read whole, split into forenames and surname, held against the register and against their email. Pure functions."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services import normalise
from app.services.identity import NICKNAMES

_TITLES = {"mr", "mrs", "ms", "miss", "mx", "dr", "sir", "dame", "prof", "professor", "lord", "lady", "rev", "reverend"}
_PARTICLES = {"de", "da", "del", "della", "di", "du", "dos", "van", "von", "der", "den", "la", "le", "ter", "ten", "bin", "al", "el"}
# What follows a comma in a plain name ("John Smith, MBA"), so the name is not in register order.
_AFTER_NAME = {"mba", "bsc", "msc", "ba", "ma", "phd", "aca", "acca", "fca", "fcca", "cta", "obe", "mbe", "cbe", "jr", "sr", "junior", "senior", "ceo", "cfo", "coo",
               "cto", "cmo", "founder", "co-founder", "director", "manager", "managing", "owner", "partner", "secretary", "chairman", "chair", "president", "head",
               "sales", "accounts", "ltd", "limited", "llp", "plc", "uk"}
_SHARED = {"info", "support", "sales", "admin", "contact", "hello", "office", "enquiries", "enquiry", "accounts", "account", "mail", "email", "team", "hr", "jobs",
           "careers", "recruitment", "marketing", "service", "services", "bookings", "booking", "orders", "order", "reception", "help", "helpdesk", "general", "press",
           "media", "billing", "customer", "customers", "customerservice", "customerservices", "payable", "receivable", "finance", "invoices", "invoice", "purchasing",
           "purchase", "ledger", "payroll", "warehouse", "transport", "shop", "store", "web", "website", "online", "noreply", "reply", "no", "the", "dept", "department",
           "manager", "director", "directors", "secretary", "post", "postmaster", "webmaster", "export", "uk", "co", "ltd", "new", "business", "group",
           "front", "desk", "trade", "counter", "property", "properties", "lettings", "letting", "lets", "rentals", "guest", "guests", "relations", "management", "maintenance",
           "repairs", "parts", "workshop", "showroom", "branch", "depot", "head", "studio", "clinic", "surgery", "practice", "school", "events", "event", "weddings",
           "catering", "kitchen", "restaurant", "hotel", "reservations", "stay", "visit", "talk", "ask", "get", "touch", "quotes", "quote", "estimates", "estimating",
           "projects", "project", "design", "production", "operations", "logistics", "dispatch", "deliveries", "delivery", "stock", "supplies", "wholesale", "retail",
           "commercial", "technical", "engineering", "installations", "install", "it", "tech", "digital", "data", "protection", "privacy", "legal", "compliance", "safety",
           "quality", "training", "learning", "admissions", "membership", "members", "client", "clients", "care", "customercare", "complaints", "returns", "feedback",
           "communications", "comms", "news", "newsroom", "pr", "investor", "investors", "ir", "partners", "partnerships", "suppliers", "vendor", "procurement", "buying",
           "credit", "control", "accountspayable", "payments", "remittance", "vat", "company", "corporate", "people", "talent", "vacancies", "work", "with", "us", "our",
           "your", "my", "all", "main", "central", "north", "south", "east", "west", "london", "emergency", "outofhours", "claims", "insurance", "mortgages", "sale"}
_SHORT_FORMS = {"anthony": ("tony",), "antony": ("tony",), "elizabeth": ("liz", "beth", "betty", "lizzie"), "margaret": ("peggy", "meg", "maggie"), "john": ("jack",),
                "henry": ("harry",), "harold": ("harry",), "charles": ("chuck",), "andrew": ("drew",), "edward": ("ned", "ted"), "theodore": ("ted",),
                "alexandra": ("sandra", "lexi"), "frederick": ("eric",), "rebecca": ("becky",), "victoria": ("tori",), "christopher": ("kit",)}


def _fold(text: Any) -> str:
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain.lower())


def _words(text: Any) -> List[str]:
    return [w for w in (_fold(p) for p in str(text or "").split()) if w]


def _nice(text: str) -> str:
    return " ".join(normalise.person_name(w) if w.isupper() and len(w.strip(".")) > 1 else w for w in text.split())


def _bare(word: str) -> str:
    return word.lower().strip(".,")


def register_parts(raw: Any) -> Optional[Tuple[str, str]]:
    """(forenames, surname) of a name written surname first ("MEEKING, Nigel David"), or None when it is not written that way."""
    text = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", " ", str(raw or ""))).strip()
    if "," not in text:
        return None
    last, rest = [p.strip() for p in text.split(",", 1)]
    fores = [w for w in rest.split(",")[0].split() if _bare(w) not in _TITLES]
    surname = last.split()
    if not surname or not fores or len(fores) > 5 or any(_bare(w) in _AFTER_NAME for w in fores) or re.search(r"\d|@", text):
        return None
    lead = [w for w in surname[:-1] if _bare(w) not in _PARTICLES]
    if lead and not (last.isupper() and not rest.isupper() and len(surname) <= 4):
        return None  # "John Smith, Leeds": more than one plain word before the comma is already a full name
    return _nice(" ".join(fores)), normalise.person_name(last) if last.isupper() else last


def clean(raw: Any) -> str:
    """The name as a person is addressed: "MEEKING, Nigel David" -> "Nigel Meeking". Any other name is only tidied, never shortened."""
    text = re.sub(r"\s+", " ", str(raw or "")).strip()
    parts = register_parts(text)
    if not parts:
        return text
    return f"{parts[0].split()[0]} {parts[1]}"


def split(raw: Any) -> Tuple[str, str]:
    """(forenames, surname). A one-word name has no surname; "Ludwig van Beethoven" keeps "van Beethoven" together."""
    parts = register_parts(raw)
    if parts:
        return parts
    words = [w for w in re.sub(r"\([^)]*\)", " ", str(raw or "")).split(",")[0].split() if _bare(w) not in _TITLES]
    if len(words) < 2:
        return " ".join(words), ""
    at = len(words) - 1
    while at > 1 and _bare(words[at - 1]) in _PARTICLES:
        at -= 1
    return " ".join(words[:at]), " ".join(words[at:])


def merge_names(raw: Any) -> Dict[str, str]:
    """{first_name, last_name} for an email's merge fields: the first forename only."""
    fores, last = split(raw)
    return {"first_name": fores.split()[0] if fores else "", "last_name": last}


def _same_first(token: str, forename: str) -> bool:
    if len(token) == 1 or len(forename) == 1:
        return token[0] == forename[0]
    return token == forename or token[:2] == forename[:2] or token in NICKNAMES.get(forename, []) or token in _SHORT_FORMS.get(forename, ()) \
        or forename in _SHORT_FORMS.get(token, ())


def fits_email(name: Any, email: Any, company: Any = "") -> Optional[bool]:
    """Whether a personal address can be this contact's own. None when the address does not say (a shared inbox, or one word we cannot read)."""
    local = str(email or "").split("@")[0].split("+")[0].lower()
    tokens = [t for t in (_fold(p) for p in re.split(r"[._\-]+", local)) if t]
    fores, last = split(name)
    first_words, last_words = _words(fores), [w for w in _words(re.sub(r"[-–]", " ", last)) if w not in _PARTICLES]
    if "@" not in str(email or "") or not tokens or not (first_words or last_words):
        return None
    if (any(t in _SHARED for t in tokens) and not set(tokens) & {*first_words, *last_words}) or any(t in _words(company) and t not in {*first_words, *last_words} for t in tokens):
        return None
    if len(tokens) == 1:
        one, whole = tokens[0], "".join(last_words)
        if whole and whole in one:
            rest = one.replace(whole, "", 1)
            return True if not rest or any(_same_first(rest, f) for f in first_words) else None
        return True if any(one == f or one in NICKNAMES.get(f, []) for f in first_words) else None
    if not last_words:
        return any(_same_first(t, f) for t in tokens for f in first_words) or (None if all(len(t) == 1 for t in tokens) else False)
    whole = _fold(last)
    hits = [t for t in tokens if t == whole or t in last_words or (len(t) == 1 and any(w[0] == t for w in last_words))]
    for hit in hits:
        others = list(tokens)
        others.remove(hit)
        others = [t for t in others if t not in last_words]
        if not others or not first_words or any(_same_first(t, f) for t in others for f in first_words):
            return True
    return None if all(len(t) == 1 for t in tokens) else False


def may_greet(name: Any, email: Any, company: Any = "") -> bool:
    """False when the address plainly belongs to someone of another name: that name is never used to greet its owner."""
    return fits_email(name, email, company) is not False


def _people(officers: Any) -> List[Dict[str, Any]]:
    from app.services.company_contacts import is_company_name

    return [o for o in (officers if isinstance(officers, list) else []) if isinstance(o, dict) and o.get("name")
            and not str(o.get("role") or "").lower().startswith("corporate") and not is_company_name(o["name"])]


def completed(name: Any, officers: Any, email: Any = "") -> str:
    """The full name when the saved one is only the forenames of exactly one current officer on the register, else "".
    One forename alone is completed only when the address also carries that officer's surname."""
    words = _words(str(name or "").replace(",", " "))
    if not words:
        return ""
    found = set()
    for o in _people(officers):
        parts = register_parts(o["name"])
        fores, last = parts or split(o["name"])
        fore_words, last_words = _words(fores), _words(re.sub(r"[-–]", " ", last))
        if not last_words:
            continue
        if len(words) > 1 and words[0] in fore_words and set(words[1:]) & {*last_words, _fold(last)}:
            return ""  # somebody on the register really has this name
        if o.get("resigned_on") or fore_words[:len(words)] != words:
            continue
        if len(words) == 1 and _fold(last) not in _fold(str(email or "").split("@")[0]):
            continue
        found.add(f"{fores.split()[0]} {last}")
    if len(found) != 1:
        return ""
    full = found.pop()
    if len(words) > 1 and words[-1] in _fold(str(email or "").split("@")[0]) and not fits_email(full, email):
        return ""  # the address carries the saved name's last word, so that word is the surname
    return full


def check(name: Any, email: Any = "", officers: Any = None, company: Any = "") -> Optional[Dict[str, str]]:
    """What is wrong with a saved contact's name, or None. `suggest` is the full name when the register settles it."""
    text = clean(name)
    if not text or "@" in text:
        return None
    full = completed(text, officers, email)
    if full:
        return {"code": "incomplete", "suggest": full, "text": f'Only the forenames "{text}" are saved. Companies House lists {full}.'}
    if fits_email(text, email, company) is False:
        return {"code": "email_mismatch", "suggest": "", "text": f'The name "{text}" and the address {email} do not match, so emails greet this contact without a name. Check which is right.'}
    if not split(text)[1]:
        return {"code": "no_surname", "suggest": "", "text": f'Only "{text}" is saved, with no surname. Add the surname.'}
    return None


def with_full_names(research: Any, officers: Any) -> Any:
    """A research result whose people and team carry the register's full name wherever only forenames were read. Stored data is not changed."""
    if not isinstance(research, dict) or not officers:
        return research
    out = dict(research)
    for key in ("people", "team"):
        if isinstance(out.get(key), list):
            out[key] = [{**p, "name": completed(p.get("name"), officers, p.get("email")) or p.get("name")} if isinstance(p, dict) else p for p in out[key]]
    return out


_WORD = r"(?:(?:Mc|Mac|[OD]['’])?[A-ZÀ-ÖØ-Þ][a-zß-öø-ÿ]+(?:[-'’][A-ZÀ-ÖØ-Þ]?[a-zß-öø-ÿ]+)*)"
_PART = r"(?:" + "|".join(sorted(_PARTICLES)) + r")"
_RUN = rf"{_WORD}(?:[ \t]+(?:{_PART}[ \t]+)*(?:{_WORD}|[A-Z]\.?(?=[ \t])))*"
_CAPS = r"[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ'’\-]+"
_NAMED = re.compile(rf"(?<![\w'’\-])(?:(?P<last>{_CAPS}(?:[ \t]+{_CAPS}){{0,3}}),[ \t]*(?P<fores>{_RUN})|(?P<plain>{_RUN}))(?![\w])")


def _trim(words: List[str], company: List[str], not_names: Iterable[str]) -> List[str]:
    """The name inside a run of capitalised words: labels and the company's own name in front of it, or its own name after it, are dropped."""
    drop = {*not_names, *_TITLES}
    while words and (_bare(words[0]) in drop or (len(words) > 2 and _fold(words[0]) in company)):
        words = words[1:]
    tail = 0
    while tail < len(words) and _fold(words[len(words) - 1 - tail]) in company:
        tail += 1
    if tail >= 2:  # one shared word can be the surname itself ("Nigel Meeking" of Meeking Ltd)
        words = words[:len(words) - tail]
    return words


def named_with_role(text: str, roles: "re.Pattern[str]", company: str = "", not_names: Iterable[str] = (), gap: int = 40) -> Optional[Tuple[str, str]]:
    """(full name, role) for the first job title in the text with a person's name just before it. The whole name is read, in either order."""
    firm = _words(company)
    for role in roles.finditer(text or ""):
        near = text[max(0, role.start() - 160):role.start()]
        for m in reversed(list(_NAMED.finditer(near))):
            if len(near) - m.end() > gap:
                break
            fores = m.group("fores")
            if fores:
                last = m.group("last")
                if not any(_fold(w) in firm or _bare(w) in {*not_names, *_AFTER_NAME} for w in last.split()) or (len(last.split()) == 1 and _fold(last) in firm):
                    name = clean(f"{last}, {fores}")
                    if "," not in name:
                        return name, role.group(0)
            words = _trim((fores or m.group("plain")).split(), firm, not_names)
            if 2 <= len(words) <= 4 and not any(_bare(w) in not_names for w in words) and not all(_fold(w) in firm for w in words):
                return " ".join(words), role.group(0)
    return None
