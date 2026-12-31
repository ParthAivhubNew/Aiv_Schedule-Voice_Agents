"""The code that checks what the AI turned a sentence into, before any search runs.

The model fills the filter shape and nothing else; this module is ordinary, tested code that fixes what it is known to get wrong. Same
sentence and same model output give the same filters, every time. Every change is returned as a plain sentence in `changes`, so the screen
can show it and the person can see exactly what was searched.

  guard(message, filters, current) -> Guarded(filters, changes, clarify, refuse)

- refuse: something asked for cannot be done with the data held (a certification, a staff count). The search is not run: the person is told
  why and what can be done instead. Nothing is ever widened to "everyone" to make up for it.
- clarify: a word that is probably a misspelling of something we know ("bcrop"). The person is asked, not guessed at.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.services import search_synonyms

# Certifications a person may ask for. Only B Corp is searchable (B Lab's list when loaded, else the company's own website); the rest are refused.
CERTIFICATIONS: Dict[str, str] = {"bcorp": "B Corp", "iso9001": "ISO 9001", "iso14001": "ISO 14001", "cyberessentials": "Cyber Essentials",
                                  "investorsinpeople": "Investors in People", "fairtrade": "Fairtrade"}
# County -> the postcode areas that cover most of it. Postcode areas do not follow county lines exactly, so the screen says "by postcode area".
COUNTIES: Dict[str, List[str]] = {
    "oxfordshire": ["OX"], "buckinghamshire": ["HP", "MK"], "berkshire": ["RG", "SL"], "hertfordshire": ["AL", "SG", "WD", "EN"],
    "bedfordshire": ["LU", "MK"], "cambridgeshire": ["CB", "PE"], "suffolk": ["IP"], "norfolk": ["NR"], "essex": ["CM", "CO", "SS", "RM"],
    "kent": ["CT", "ME", "TN", "DA", "BR"], "surrey": ["GU", "KT", "RH", "CR", "SM"], "sussex": ["BN", "RH", "TN"], "east sussex": ["BN", "TN"],
    "west sussex": ["BN", "RH", "PO"], "hampshire": ["SO", "PO", "GU", "RG", "SP"], "dorset": ["BH", "DT"], "wiltshire": ["SN", "SP", "BA"],
    "somerset": ["BA", "TA"], "devon": ["EX", "PL", "TQ"], "cornwall": ["TR", "PL"], "gloucestershire": ["GL"], "worcestershire": ["WR"],
    "herefordshire": ["HR"], "shropshire": ["SY", "TF"], "staffordshire": ["ST", "WS"], "warwickshire": ["CV"], "northamptonshire": ["NN"],
    "leicestershire": ["LE"], "rutland": ["LE"], "nottinghamshire": ["NG"], "derbyshire": ["DE", "SK"], "lincolnshire": ["LN", "PE"],
    "cheshire": ["CW", "WA", "SK", "CH"], "lancashire": ["PR", "BB", "FY", "LA"], "cumbria": ["CA", "LA"], "northumberland": ["NE", "TD"],
    "durham": ["DH", "DL"], "north yorkshire": ["YO", "DL", "HG"], "west yorkshire": ["LS", "BD", "HD", "WF", "HX"], "south yorkshire": ["S", "DN"],
    "merseyside": ["L", "CH", "WA"], "greater manchester": ["M", "OL", "SK", "BL", "WN"], "isle of wight": ["PO"],
}
# ONS county codes (the ONSPD "cty" column) of counties that still have a county council. A postcode the ONS puts in one of these is in the county,
# village or not. Counties that became unitary areas (Cumbria, North Yorkshire, Somerset, Buckinghamshire, Northamptonshire, Dorset) have no code
# here and keep using their postcode areas. Check the codes against the loaded file: SELECT county, count(*) FROM postcode_lookup GROUP BY 1.
COUNTY_CODES: Dict[str, str] = {
    "cambridgeshire": "E10000003", "derbyshire": "E10000007", "devon": "E10000008", "east sussex": "E10000011", "essex": "E10000012",
    "gloucestershire": "E10000013", "hampshire": "E10000014", "hertfordshire": "E10000015", "kent": "E10000016", "lancashire": "E10000017",
    "leicestershire": "E10000018", "lincolnshire": "E10000019", "norfolk": "E10000020", "nottinghamshire": "E10000024", "oxfordshire": "E10000025",
    "staffordshire": "E10000028", "suffolk": "E10000029", "surrey": "E10000030", "warwickshire": "E10000031", "west sussex": "E10000032",
    "worcestershire": "E10000034",
}


def county_of_prefixes(prefixes: List[str]) -> str:
    """The county whose postcode areas are exactly these, or "" (also "" when two counties share them)."""
    have = sorted({str(p).strip().upper() for p in prefixes or [] if str(p).strip()})
    hits = [c for c, areas in COUNTIES.items() if have and sorted(areas) == have]
    return hits[0] if len(hits) == 1 else ""


_CUE = r"(?:not|no|exclude|excluding|except|without|leave out|leaving out|omit|ignore|other than|apart from|but not)"
_STAFF = r"(?:staff|employees|employee|people|workers|headcount|team members)"
_BAND_WORDS = re.compile(r"\b(micro|small|medium|large|big|dormant)\b", re.I)
_STAFF_COUNT = re.compile(
    rf"(?:\b\d[\d,]*\s*(?:\+|plus|and over|and above|or more|or fewer|or less|and under)?\s*{_STAFF}\b"
    rf"|\b(?:more than|over|under|fewer than|less than|at least|up to|around|about)\s+\d[\d,]*\s*{_STAFF}\b"
    rf"|\b{_STAFF}\s*(?:of|:)?\s*(?:more than|over|under|at least|between|from)?\s*\d[\d,]*\+?)", re.I)


@dataclass
class Guarded:
    filters: Dict[str, Any]
    changes: List[str] = field(default_factory=list)  # one plain sentence per thing the code changed, shown to the person
    clarify: Optional[Dict[str, Any]] = None  # {"question": ..., "options": [...]}
    refuse: str = ""  # why the search was not run
    widen_offers: List[Dict[str, Any]] = field(default_factory=list)  # D-10: related trades not asked for, offered as one-tap buttons instead of widened by default
    trades: List[str] = field(default_factory=list)  # the trades (search_synonyms groups) this message was searched for by their SIC codes


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _stem(word: str) -> str:
    w = word.lower().strip()
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def asked_to_exclude(term: str, message: str) -> bool:
    """True when the message itself says to leave `term` out: an exclusion word followed, in the same clause, by the term ("not churches")."""
    t = _stem(re.sub(r"\s+", " ", str(term or "").strip().lower()))
    if not t:
        return False
    for clause in re.split(r"[.;\n]|,(?!\s*\d)", str(message or "").lower()):
        for cue in re.finditer(_CUE + r"\b", clause):
            tail = clause[cue.end():]
            # "not churches or schools": the cue covers the rest of its clause, up to the next "but" or "and only"
            tail = re.split(r"\b(?:but|and only|only)\b", tail)[0]
            if re.search(r"\b" + re.escape(t) + r"[a-z]{0,2}\b", tail):
                return True
    return False


def _positive_words(filters: Dict[str, Any], message: str) -> List[str]:
    words: List[str] = []
    for key in ("keyword", "sector", "sic_codes"):
        words += [str(w).lower() for w in filters.get(key) or []]
    if filters.get("name_contains"):
        words.append(str(filters["name_contains"]).lower())
    return words


def _drop_unasked_exclusions(message: str, filters: Dict[str, Any], current: Dict[str, Any], out: Guarded) -> None:
    """AI-1: an exclusion the person did not ask for, or one that repeats what they did ask for, is dropped ("Bcorp companies" is never "not b corp")."""
    positive = _positive_words(filters, message)
    for key in ("not_keyword", "exclude_items"):
        kept: List[str] = []
        carried = {str(t).lower() for t in current.get(key) or []}  # asked for on an earlier turn: stays
        for term in filters.get(key) or []:
            low = str(term).lower()
            repeats = any(_squash(low) and (_squash(low) in _squash(p) or _squash(p) in _squash(low)) for p in positive if _squash(p))
            if low in carried and not repeats:
                kept.append(term)
            elif asked_to_exclude(low, message) and not repeats:
                kept.append(term)
            else:
                out.changes.append(f"Did not leave out \"{term}\": you did not ask for that" if not repeats else f"Did not leave out \"{term}\": it is what you asked to find")
        if kept:
            filters[key] = kept
        else:
            filters.pop(key, None)


def _certification(message: str, out: Guarded, bcorp_listed: bool = False) -> None:
    """Certifications other than B Corp are not held, and a near-miss of one is asked about rather than guessed (AI-5)."""
    words = re.findall(r"[a-z0-9]+", str(message or "").lower())
    for cand in words + [x + y for x, y in zip(words, words[1:])]:  # "bcorp", "b-corp" and "b corp" all squash to one word
        if cand in CERTIFICATIONS and cand != "bcorp":
            out.refuse = (f"We do not hold {CERTIFICATIONS[cand]} certification for companies, so I cannot filter by it and have not run a search. "
                          f"I can search by trade, place, size or contacts instead.")
            return
    if asks_bcorp(message):
        return  # "B Corps" is asked plainly; "corps" must not read as a misspelling
    for tok in re.findall(r"[a-z0-9]+", str(message or "").lower()):
        if len(tok) < 5 or tok in CERTIFICATIONS:
            continue
        near = difflib.get_close_matches(tok, list(CERTIFICATIONS), n=1, cutoff=0.8)
        if near and not search_synonyms._group_of(tok):
            if near[0] != "bcorp":
                held = " We do not hold certification data, so I would not be able to filter by it."
            else:
                held = " I can search B Lab's list of certified B Corps." if bcorp_listed else " I can search what companies say on their own websites."
            out.clarify = {"question": f"Did you mean {CERTIFICATIONS[near[0]]}?{held}",
                           "options": [CERTIFICATIONS[near[0]], "No, something else"]}
            return


_BCORP_WORDS = re.compile(r"\bb[\s-]?corp(?:oration)?s?\b", re.I)


def _without_bcorp(word: Any) -> str:
    """A trade or name word with the B Corp certification taken out: "certified b corp" -> "", "B Corp accountants" -> "accountants"."""
    w = str(word or "").strip()
    if not _BCORP_WORDS.search(w):
        return w
    rest = re.sub(r"\b(?:certified|accredited|registered|certification|companies|company|businesses|business|firms?)\b", " ", _BCORP_WORDS.sub(" ", w), flags=re.I)
    rest = " ".join(rest.split()).strip(" -,&")
    return rest if len(re.sub(r"[^a-z]", "", rest.lower())) >= 3 else ""


def asks_bcorp(message: str) -> bool:
    return bool(_BCORP_WORDS.search(str(message or "")))


def _bcorp(message: str, filters: Dict[str, Any], out: Guarded, listed: bool) -> None:
    """T-1: "B Corp" is searched on B Lab's list when it is loaded, else on the company's own claim read from its website. Never both:
    every filter must hold, and B Lab's rows are not joined to the companies whose websites we read."""
    if not asks_bcorp(message):
        return
    # B Corp is a certification, not a trade: "b corp" left in the trade or name words means a company must also be called or classed
    # "B Corp", so the search finds nobody (tester, 13 Dec: "Sector: b corp, bcorp, b corporation" next to the B Corp filter).
    for key in ("sector", "keyword", "name_contains"):
        words = filters.get(key)
        if isinstance(words, list):
            kept = [c for c in (_without_bcorp(w) for w in words) if c]
            if kept != words:
                if kept:
                    filters[key] = list(dict.fromkeys(kept))
                else:
                    filters.pop(key, None)
        elif isinstance(words, str) and _BCORP_WORDS.search(words):
            cleaned = _without_bcorp(words)
            if cleaned:
                filters[key] = cleaned
            else:
                filters.pop(key, None)
    if listed:
        site = [k for k in filters.get("site") or [] if k != "bcorp"]
        if site:
            filters["site"] = site
        else:
            filters.pop("site", None)
        filters["record_sources"] = ["bcorp"]
        out.changes.append("Searched B Lab's list of certified B Corps. B Lab gives a name, town and industry, not a company number, postcode or SIC code")
        return
    filters["site"] = list(dict.fromkeys(list(filters.get("site") or []) + ["bcorp"]))
    out.changes.append("B Lab's list is not loaded yet, so this is based on what companies say on their own websites. Only companies whose site we have read can show")


def _staff_numbers(message: str, filters: Dict[str, Any], out: Guarded) -> None:
    """AI-6: a staff count is an employee filter (employees_min / employees_max, from filed accounts), never a size band: "20 and over" is not Medium/large."""
    low = str(message or "").lower().replace(",", "")
    if not _STAFF_COUNT.search(low):
        return
    num = r"(\d+)"
    lo = hi = None
    if m := re.search(rf"(?:between\s+)?{num}\s*(?:{_STAFF}\s*)?(?:to|-|–|—)\s*{num}\s*{_STAFF}|between {num} and {num}\s*{_STAFF}"
                      rf"|{_STAFF}\s*(?:of\s+)?(?:between\s+|from\s+)?{num}\s*(?:to|-|–|—|and)\s*{num}\b", low):
        lo, hi = sorted(int(g) for g in m.groups() if g)  # "10 to 49 employees" once read "49 employees" alone, as 49 or more
    elif m := re.search(rf"(?:fewer than|less than|under|below)\s+{num}\s*{_STAFF}", low):
        hi = int(m.group(1)) - 1
    elif m := re.search(rf"{num}\s*(?:{_STAFF}\s*)?(?:or fewer|or less|and under|and below|or under)", low):
        hi = int(m.group(1))
    elif m := re.search(rf"up to {num}\s*{_STAFF}", low):
        hi = int(m.group(1))
    elif m := re.search(rf"(?:more than|over|above|greater than)\s+{num}\s*{_STAFF}", low):
        lo = int(m.group(1)) + 1
    elif m := re.search(rf"(?:at least)\s+{num}\s*{_STAFF}|{num}\s*(?:{_STAFF}\s*)?(?:\+|plus|and over|and above|or more|or over|and more)", low):
        lo = int(next(g for g in m.groups() if g))
    elif m := re.search(rf"{num}\s*{_STAFF}|{_STAFF}\s*(?:of|:)?\s*{num}", low):
        lo = int(next(g for g in m.groups() if g))
        out.changes.append(f"Read \"{lo} employees\" as {lo} or more")
    if lo is None and hi is None:
        return
    for key in ("employees_min", "employees_max", "include_no_employees"):
        filters.pop(key, None)
    if lo is not None:
        filters["employees_min"] = lo
    if hi is not None:
        filters["employees_max"] = hi
    if not _BAND_WORDS.search(low):
        filters.pop("size_bands", None)  # the model's Medium/large guess for a head count; a band the person named is kept


_TURNOVER = re.compile(r"\b(?:turnover|revenue|sales)\b", re.I)
_MONEY = re.compile(r"(?:under|below|less than|up to|upto|max(?:imum)?|over|above|more than|at least|between)?\s*£\s*(\d[\d,]*(?:\.\d+)?)\s*(million|thousand|billion|bn|m|k)?\b", re.I)
_ANYWHERE = re.compile(r"\b(?:anywhere|nationwide|whole uk|all of the uk|across the uk|my territory)\b", re.I)


def _turnover(message: str, filters: Dict[str, Any], current: Dict[str, Any], out: Guarded) -> None:
    """AI-9: we hold no turnover figure. "Under 1 million" is answered with micro-entity accounts (limit 1m), said so, and never with Small (up to 15m)."""
    text = str(message or "")
    if not _TURNOVER.search(text):
        return
    m = _MONEY.search(text.replace(",", ""))
    if not m:
        return
    amount = float(m.group(1)) * {"m": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3, "bn": 1e9, "billion": 1e9}.get((m.group(2) or "").lower(), 1)
    upper = bool(re.search(r"under|below|less than|up to|upto|max", m.group(0), re.I))
    if not upper or amount > 1_000_000:
        out.refuse = ("We do not hold turnover figures for companies, and Dun & Bradstreet is not connected yet, so I cannot filter by revenue and have not run a search. "
                      "The only turnover limit I can use is micro-entity accounts (turnover under £1 million). I can also search by trade, place or contacts.")
        return
    filters["size_bands"] = ["micro"]
    out.changes.append("Using micro-entity accounts (turnover under £1m) from filed accounts; Dun & Bradstreet is not connected, so there is no turnover estimate")
    placed = any(filters.get(k) for k in ("towns", "postcode_prefixes", "local_authorities")) or _ANYWHERE.search(text)
    if not placed and not any((current or {}).get(k) for k in ("towns", "postcode_prefixes", "local_authorities")):
        out.clarify = {"question": "Where? Turnover is not held, so I can use micro-entity accounts (turnover under £1m). Which area should I search?",
                       "options": ["My territory", "Anywhere in the UK"], "append": True}


def turnover_precheck(message: str, current: Dict[str, Any]) -> Optional[Guarded]:
    """The answer to a turnover request that needs no model: the "Where?" question or the refusal, or None when the search can go ahead."""
    out = Guarded({})
    _turnover(message, {}, current or {}, out)
    return out if (out.refuse or out.clarify) else None


# Words that take a contact filter off: "without the email or phone filter", "remove the phone filter", "whether or not they have an email".
# The word must come just before the contact (three words at most between), so "without a website but with a phone" still asks for a phone.
_DROP_CONTACT = re.compile(r"\b(?:without|remove|removing|drop|dropping|clear|take off|turn off|no need for|don'?t need|do not need|regardless of|"
                           r"whether or not|with or without|ignore|ignoring)\b(?:\W+\w+){0,3}?\W+(?:e-?mails?|phones?|telephone|mobile|landline)\b")

_DROP_WEBSITE = re.compile(r"\b(?:without|remove|removing|drop|dropping|clear|take off|turn off|no need for|don'?t need|do not need|regardless of|"
                           r"whether or not|with or without|ignore|ignoring)\b(?:\W+\w+){0,3}?\W+(?:websites?|web ?sites?)\b")


def _contact_logic(message: str, filters: Dict[str, Any], out: Guarded) -> None:
    """AI-7: "phone and email" means both; "phone or email" means either. What the message says decides, not what the model picked."""
    low = str(message or "").lower()
    wants_phone = bool(re.search(r"\b(phone|phones|telephone|number|mobile|landline)\b", low))
    wants_email = bool(re.search(r"\be-?mails?\b", low))
    if _DROP_WEBSITE.search(low) and filters.pop("has_website", None):
        out.changes.append("Took off the website filter")  # the assistant's own offer when nobody has a website on file
    if (wants_phone or wants_email) and _DROP_CONTACT.search(low):
        # "Show them all, without the email or phone filter" (the assistant's own offer, tester 13 Dec) took the filter off, not on
        gone = [k for k in ("has_email_or_phone", *(["has_phone"] if wants_phone else []), *(["has_email"] if wants_email else [])) if filters.pop(k, None)]
        if gone:
            out.changes.append("Took off the " + ("phone or email" if "has_email_or_phone" in gone else " and ".join(k[4:] for k in gone)) + " filter")
        return
    if not (wants_phone and wants_email):
        return
    either = bool(re.search(r"\b(phone|phones|telephone|number|mobile)\b\s*(?:number)?\s*or\s*(?:an?\s*)?e-?mail|\be-?mails?\b\s*or\s*(?:an?\s*)?(phone|telephone|number|mobile)", low)) and not re.search(r"\bboth\b", low)
    if either:
        for key in ("has_phone", "has_email"):
            filters.pop(key, None)
        filters["has_email_or_phone"] = True
    else:
        if filters.pop("has_email_or_phone", None):
            out.changes.append("Read \"phone and email\" as both, not either")
        filters["has_phone"] = True
        filters["has_email"] = True


def _trades_to_sic(filters: Dict[str, Any], out: Guarded, message: str = "") -> None:
    """AI-3: a trade word we have SIC codes for is searched by those codes (the company's main activity), not as a word in names and trade
    text: that is how "electricians" used to bring in manufacturers of electrical equipment."""
    if filters.get("include_secondary_activity"):
        return
    named = search_synonyms.groups_in(message) if message else []
    low_msg = str(message or "").lower()
    named = [g for g in named if not any(re.search(rf"\b(?:not|no|excluding|exclude|except|without|other than)\s+(?:\w+\s+){{0,2}}{re.escape(w)}\b", low_msg)
                                          for w in search_synonyms.GROUPS[g][0])]
    searched_trade = any(filters.get(k) for k in ("sector", "sic_codes"))
    if named and searched_trade and not re.match(r"^\s*also\s+include\b", low_msg):
        # The trade the person named decides the codes, not the synonyms the model picked: "IT companies" was searched as software one
        # time, IT consultancy the next, so the same question gave different counts.
        codes = list(dict.fromkeys(c for g in named for c in search_synonyms.GROUPS[g][1]))
        codes += [c for c in filters.get("sic_codes") or [] if c not in codes and re.search(rf"\b{re.escape(str(c))}\b", message)]
        dropped = [str(s) for s in filters.get("sector") or [] if not re.search(rf"\b{re.escape(str(s).lower())}\b", message.lower())]
        kept = [str(s) for s in filters.get("sector") or [] if str(s) not in dropped and not search_synonyms.expand(str(s))[1]]
        filters["sic_codes"] = codes
        out.trades += [g for g in named if g not in out.trades]
        label = ", ".join(f'"{search_synonyms.LABELS.get(g, g)}"' for g in named)
        out.changes.append(f"Searched {label} by {'its' if len(named) == 1 else 'their'} SIC codes ({', '.join(codes)}), the company's main activity")
        if kept:
            filters["sector"] = kept
        else:
            filters.pop("sector", None)
        return
    sectors = [str(s) for s in filters.get("sector") or []]
    if not sectors:
        return
    rest: List[str] = []
    codes: List[str] = list(filters.get("sic_codes") or [])
    for word in sectors:
        _words, sics = search_synonyms.expand(word)
        if sics:
            for c in sics:
                if c not in codes:
                    codes.append(c)
            if search_synonyms.group_of(word) and search_synonyms.group_of(word) not in out.trades:
                out.trades.append(search_synonyms.group_of(word))
            out.changes.append(f"Searched \"{word}\" by its SIC codes ({', '.join(sics)}), the company's main activity")
        else:
            rest.append(word)
    if codes != list(filters.get("sic_codes") or []):
        filters["sic_codes"] = codes
        # The model adds its own synonyms of the trade ("heating" for plumbers). The codes already cover the trade, so a word the person did
        # not type is dropped: kept, it would narrow the search to companies that also carry that word.
        low = " " + re.sub(r"\s+", " ", str(message or "").lower()) + " "
        typed = [w for w in rest if re.search(rf"[^a-z]{re.escape(w.strip().lower())}", low)] if message else rest
        if len(typed) < len(rest):
            out.changes.append("Left out words the person did not type: " + ", ".join(w for w in rest if w not in typed))
        rest = typed
        if rest:
            filters["sector"] = rest
        else:
            filters.pop("sector", None)


def _typed_codes(message: str) -> set:
    low = re.sub(r"[^a-z0-9 ]", " ", str(message or "").lower()).split()
    codes: set = set()
    for cand in low + [" ".join(p) for p in zip(low, low[1:])]:
        codes |= set(search_synonyms.expand(cand)[1])
    return codes


_RELATED_TRADES: Dict[str, tuple] = {
    "56102": ("56101",),  # cafes -> offer restaurants
    "56101": ("56102",),  # restaurants -> offer cafes
}


def _widening(message: str, filters: Dict[str, Any], out: Guarded, current: Optional[Dict[str, Any]] = None) -> None:
    """D-10: a trade code the person did not ask for ("restaurants" on a "cafes" search) is NOT included by default.
    Any unasked SIC codes are stripped from filters["sic_codes"] and returned in out.widen_offers so the chat can offer
    a one-tap button ("Also include restaurants (+59)"). Related sibling trades (e.g. restaurants for cafes) are also offered."""
    codes = [str(c) for c in filters.get("sic_codes") or []]
    if not codes or not str(message or "").strip():
        return
    typed = _typed_codes(message) | {c for c in codes if re.search(rf"\b{re.escape(c)}\b", str(message))}
    if re.match(r"^\s*also\s+include\b", str(message or ""), re.I):
        typed |= {str(c) for c in (current or {}).get("sic_codes") or []}
    if not typed:
        return
    extra = [c for c in codes if c not in typed]
    if extra:
        filters["sic_codes"] = [c for c in codes if c in typed]
    seen_offer = set(filters.get("sic_codes") or [])
    offers: List[Dict[str, Any]] = []
    for c in extra:
        if c not in seen_offer:
            seen_offer.add(c)
            offers.append({"term": search_synonyms.sic_label([c]), "short": search_synonyms.trade_short_name([c]), "sic_codes": [c]})
    for c in list(filters.get("sic_codes") or []):
        for rel in _RELATED_TRADES.get(c, ()):
            if rel not in seen_offer and rel not in typed:
                seen_offer.add(rel)
                offers.append({"term": search_synonyms.sic_label([rel]), "short": search_synonyms.trade_short_name([rel]), "sic_codes": [rel]})
    out.widen_offers = offers


def _register_types(message: str, filters: Dict[str, Any], out: Guarded) -> None:
    """A trade searched by its SIC codes also takes the food hygiene and care registers' own type for it. Their records have no SIC code,
    so the codes alone left them all out: "restaurants in Leeds" answered 6 when the register holds about 1,950, and "pubs in Cherwell" 0.
    Only for a trade named in this message and still searched by all its codes; a follow-up carries the types with the rest of the search,
    and SIC codes the person picked themselves stay exactly those codes."""
    have = {str(c) for c in filters.get("sic_codes") or []}
    if not have or filters.get("record_sources"):
        return
    named = list(out.trades)
    if re.match(r"^\s*also\s+include\b", str(message or ""), re.I):
        named += [g for g in search_synonyms.groups_in(message) if g not in named]
    kept = [g for g in named if set(search_synonyms.GROUPS[g][1]) <= have]
    types = [t for t in search_synonyms.register_types(kept) if t not in (filters.get("industry_types") or [])]
    if not types:
        return
    filters["industry_types"] = list(filters.get("industry_types") or []) + types
    out.changes.append("Included the food hygiene and care registers' entries listed as " + ", ".join(types) + ", which carry no SIC code")


def county_label(prefixes: List[str]) -> str:
    """"Oxfordshire (by postcode area)" when the postcode areas are exactly one county's, else "". One chip for a county, not a chip per town.
    Postcode areas do not follow county lines exactly, so the chip says "by postcode area"."""
    have = sorted({str(p).strip().upper() for p in prefixes or [] if str(p).strip()})
    if not have:
        return ""
    hits = [c for c, areas in COUNTIES.items() if sorted(areas) == have]
    return f"{hits[0].title()} (by postcode area)" if len(hits) == 1 else ""


def _county(message: str, filters: Dict[str, Any], out: Guarded) -> None:
    """AI-4: a county is searched by its postcode areas, not by a list of towns the model made up (which misses villages)."""
    low = " " + re.sub(r"\s+", " ", str(message or "").lower()) + " "
    named = [c for c in sorted(COUNTIES, key=len, reverse=True) if re.search(rf"[^a-z]{c}(?![a-z])", low)]
    named = [c for c in named if not any(c != o and c in o for o in named)]
    if not named:
        return
    # Towns the person typed themselves are kept. Any other town (Oxford and Banbury invented for "Oxfordshire", or "Oxfordshire" itself as a town)
    # is the model's guess at the county, so the county's postcode areas replace it.
    towns = [str(t) for t in filters.get("towns") or []]
    typed = [t for t in towns if t.strip().lower() not in COUNTIES and re.search(rf"[^a-z]{re.escape(t.strip().lower())}(?![a-z])", low)]
    if towns and len(typed) == len(towns):
        return
    areas: List[str] = []
    for c in named:
        areas += [a for a in COUNTIES[c] if a not in areas]
    if typed:
        filters["towns"] = typed
    else:
        filters.pop("towns", None)
    filters["postcode_prefixes"] = list(dict.fromkeys(list(filters.get("postcode_prefixes") or []) + areas))
    out.changes.append(f"Searched {', '.join(c.title() for c in named)} by postcode area ({', '.join(areas)}), not by a list of towns")


def _county_spelling(message: str, out: Guarded) -> str:
    """AI-5: a misspelt county ("oxfordhisre") is matched against our county list before anything runs. Close enough: corrected, and said. Less close: one question."""
    from app.services import search_towns

    one_word = [c for c in COUNTIES if " " not in c]
    fixed = str(message or "")
    for tok in dict.fromkeys(re.findall(r"[a-z]{6,}", fixed.lower())):
        if tok in COUNTIES or tok in search_towns._LOWER or any(c.startswith(tok) for c in one_word) or search_synonyms._group_of(tok):
            continue
        best = max(one_word, key=lambda c: difflib.SequenceMatcher(None, tok, c).ratio())
        score = difflib.SequenceMatcher(None, tok, best).ratio()
        if score >= 0.85:
            fixed = re.sub(rf"(?i)(?<![a-z]){tok}(?![a-z])", best, fixed)
            out.changes.append(f'Searching for {best.title()} (you typed "{tok}")')
        elif score >= 0.78:
            out.clarify = {"question": f'Did you mean {best.title()}? I could not find "{tok}".', "options": [best.title(), "No, something else"]}
            return fixed
    return fixed


_WHO = ("keyword", "sector", "sic_codes", "industry_types", "towns", "postcode_prefixes", "local_authorities", "near")


def _follow_up(filters: Dict[str, Any], current: Optional[Dict[str, Any]], out: Guarded, message: str = "") -> None:
    """N-2: a follow-up that names no trade and no place ("only ones with a phone") refines the search on screen instead of starting again.
    "Also include <trade>" also keeps the search on screen and merges the new trade with the existing ones."""
    cur = {k: v for k, v in (current or {}).items() if v not in (None, "", [], {})}
    if not any(cur.get(k) for k in _WHO):
        return
    also_include = bool(re.match(r"^\s*also\s+include\b", str(message or ""), re.I))
    if any(filters.get(k) for k in _WHO) and not also_include:
        return
    carried = [k for k in cur if k not in filters]
    for k in carried:
        filters[k] = list(cur[k]) if isinstance(cur[k], list) else cur[k]
    if also_include:
        for k in ("sic_codes", "sector"):
            if cur.get(k) and filters.get(k):
                merged = list(cur[k]) + [x for x in filters[k] if x not in cur[k]]
                filters[k] = merged
    if carried or also_include:
        out.changes.append("Kept the search already on screen and added what you asked for")


_TRADE_KEYS = ("keyword", "sector", "sic_codes", "industry_types")


def _carry_trade(message: str, filters: Dict[str, Any], current: Optional[Dict[str, Any]], out: Guarded) -> None:
    """A follow-up that names a new place but no trade ("now show me in Berkshire") keeps the trade on screen exactly. The model re-guessed
    it from the chat and narrowed it: software companies across several codes came back as two (boss's test, 15 Dec)."""
    cur = current or {}
    if not any(cur.get(k) for k in _TRADE_KEYS) or not any(filters.get(k) for k in _TRADE_KEYS):
        return
    low = str(message or "").lower()
    if re.match(r"^\s*also\s+include\b", low) or search_synonyms.groups_in(message):
        return
    words = [str(w) for k in ("sector", "keyword") for w in (filters.get(k) or []) if str(w).strip()]
    if any(re.search(rf"\b{re.escape(w.lower())}\b", low) for w in words):
        return  # the person typed this trade themselves
    if any(re.search(rf"\b{re.escape(str(c))}\b", low) for c in filters.get("sic_codes") or []):
        return
    before = {k: filters.get(k) for k in _TRADE_KEYS}
    for k in _TRADE_KEYS:
        filters.pop(k, None)
        if cur.get(k):
            filters[k] = list(cur[k]) if isinstance(cur[k], list) else cur[k]
    if before != {k: filters.get(k) for k in _TRADE_KEYS}:
        out.changes.append("Kept the trade from the search on screen")


def _blab_trade_and_place(filters: Dict[str, Any], out: Guarded) -> None:
    """B Lab's rows carry no SIC code or postcode: the trade is matched on its industry text, and a postcode search is said to miss them."""
    if filters.get("sic_codes") and (filters.get("sector") or filters.get("keyword")):
        filters.pop("sic_codes", None)
        filters.pop("widened_from", None)
        out.changes.append("Matched the trade on B Lab's industry text, as its list has no SIC codes")
    elif filters.get("sic_codes"):
        out.changes.append("B Lab's list has no SIC codes, so a search by SIC code cannot find its companies; name the trade instead")
    if filters.get("postcode_prefixes") or filters.get("near"):
        out.changes.append("B Lab's list has no postcodes, so a county or postcode search cannot find its companies; name a town instead")


def guard(message: str, filters: Dict[str, Any], current: Optional[Dict[str, Any]] = None, *, bcorp_listed: bool = False) -> Guarded:
    """Check one search before it runs. `filters` is what the model produced (already in the filter shape); `current` is the search already on screen.
    `bcorp_listed`: B Lab's list is loaded (business_records.bcorp_listed), so a B Corp search uses it instead of the website claim."""
    f = {k: (list(v) if isinstance(v, list) else v) for k, v in (filters or {}).items()}
    out = Guarded(filters=f)
    _certification(message, out, bcorp_listed)
    if out.refuse or out.clarify:
        return out
    blab = bcorp_listed and asks_bcorp(message)
    _bcorp(message, f, out, bcorp_listed)
    _staff_numbers(message, f, out)
    if out.refuse:
        return out
    _follow_up(f, current, out, message)
    _carry_trade(message, f, current, out)
    if f.get("legal_form") == "sole" and not any(f.get(k) for k in _WHO):
        out.clarify = {"question": "Where should I look for sole traders? Name a town or a postcode, for example Brighton or BN1.", "options": []}
        return out
    _turnover(message, f, current or {}, out)
    if out.refuse or out.clarify:
        return out
    _drop_unasked_exclusions(message, f, current or {}, out)
    _contact_logic(message, f, out)
    if not blab:
        _trades_to_sic(f, out, message)
        _widening(message, f, out, current)
        _register_types(message, f, out)
    _county(_county_spelling(message, out), f, out)
    if out.clarify:
        return out
    if blab:
        _blab_trade_and_place(f, out)
    return out


def count_words(total: int, capped: bool = False, pending: bool = False) -> str:
    """A search's count in words: "415", "10,000+", or "still being counted" when the count ran out of time (its 10,000 is a stand-in:
    the real total may be any size, 0 included). The grid says "Counting…" for the same search, so both screens agree."""
    if pending:
        return "still being counted"
    return f"{int(total or 0):,}{'+' if capped else ''}"


def _short(chip: str) -> str:
    return chip[len("Town: "):] if chip.startswith("Town: ") else chip


def summary_line(filters: Dict[str, Any], total: int, capped: bool = False, with_phone: Optional[int] = None, pending: bool = False) -> str:
    """The one line under a search, built from the filters and the count, never written by the model: "Plumbers ... · 415 companies · 12 with a phone"."""
    from app.services import lead_filters

    parts = [_short(c) for c in lead_filters.describe(filters) if c != "Status: Active" and not c.startswith("Excluding ")]  # D-9: the defaults are not news
    if pending:
        parts.append("companies still being counted, the full list shows the number")
        return " · ".join(parts)
    parts.append(f"{int(total):,}{'+' if capped else ''} {'company' if total == 1 and not capped else 'companies'}")
    if with_phone is not None:
        parts.append(f"{int(with_phone):,} with a phone")
    return " · ".join(parts)


def why_parts(card: Dict[str, Any], filters: Dict[str, Any]) -> List[Dict[str, str]]:
    """N-1: each condition one row met, with the text to show and where that value came from."""
    parts: List[Dict[str, str]] = []
    number = str(card.get("registration_number") or "")
    if number.startswith("BCORP-"):
        register = "B Lab's list"
    else:
        register = "Companies House" if card.get("tier") == "verified_registry" or number else "Web or licensed data"
    industry = f"{card.get('industry') or ''} {card.get('sic_text') or ''}".lower()
    words = [str(w).lower() for w in (filters.get("sector") or []) + (filters.get("keyword") or [])]
    hit = [w for w in words if w and w in industry]
    if filters.get("sic_codes"):
        sic = str(card.get("sic_text") or "")
        main = re.search(r"\d{4,5}", sic)
        code = main.group(0) if main else ", ".join(filters["sic_codes"])
        parts.append({"text": "SIC " + code if main else "Main activity: " + (str(card.get("industry") or "").split(",")[0] or code), "source": f"Main activity, from {register}"})
    elif hit:
        parts.append({"text": "Activity matches " + ", ".join(hit), "source": f"Activity text, from {register}"})
    pc = str(card.get("postcode") or "").upper().replace(" ", "")
    area = [p for p in filters.get("postcode_prefixes") or [] if pc.startswith(str(p).upper().replace(" ", ""))]
    where = "trading address" if card.get("address_kind") == "Trading address" else "registered office"
    if area:
        parts.append({"text": "Postcode " + str(card.get("postcode") or area[0]), "source": f"{where.capitalize()} postcode, from {register}"})
    elif filters.get("towns") and card.get("region"):
        parts.append({"text": "Town: " + str(card["region"]), "source": f"{where.capitalize()} town, from {register}"})
    lo, hi = filters.get("employees_min"), filters.get("employees_max")
    if (lo is not None or hi is not None) and card.get("employees") is not None:
        year = str(card.get("employees_on") or "")[:4]
        est = card.get("employees_source") == "estimate"
        parts.append({"text": f"{card['employees']} staff" + (f" (accounts {year})" if year and not est else " (estimate)" if est else ""),
                      "source": ("Licensed estimate, labelled as such" if est else "Average employees in the filed accounts, from Companies House") + (f", for the year to {card['employees_on']}" if card.get("employees_on") else "")})
    if filters.get("has_phone") and card.get("phone"):
        parts.append({"text": "has a phone", "source": "Phone held on the company record"})
    if filters.get("has_email") and card.get("email"):
        parts.append({"text": "has an email", "source": "Email held on the company record"})
    return parts


def why_matched(card: Dict[str, Any], filters: Dict[str, Any]) -> str:
    return " · ".join(p["text"] for p in why_parts(card, filters))


def why_sources(card: Dict[str, Any], filters: Dict[str, Any]) -> str:
    return " · ".join(f"{p['text']}: {p['source']}" for p in why_parts(card, filters))


_BY_SIC = re.compile(r'^Searched "(.+)" by its SIC codes \(([^)]*)\), the company\'s main activity$')


def tidy_changes(changes: List[str]) -> List[str]:
    """Each change said once, and every trade searched by its SIC codes in one sentence: the model often runs the search several times in
    one answer, and each run added the same "Searched ... by its SIC codes" line (tester, 13 Dec: four times over)."""
    out: List[str] = []
    words: List[str] = []
    codes: List[str] = []
    at = -1
    for c in changes or []:
        c = str(c).strip().rstrip(".")
        m = _BY_SIC.match(c)
        if m:
            if m.group(1) not in words:
                words.append(m.group(1))
            codes += [x.strip() for x in m.group(2).split(",") if x.strip() and x.strip() not in codes]
            if at < 0:
                at = len(out)
                out.append("")
            continue
        if c and c not in out:
            out.append(c)
    if at >= 0:
        named = ", ".join(f'"{w}"' for w in words)
        out[at] = (f"Searched {named} by its SIC codes ({', '.join(codes)}), the company's main activity" if len(words) == 1
                   else f"Searched {named} by their SIC codes, the company's main activity")
    return out


def reply_text(summary: str, changes: List[str], extras: List[str], ai_text: str = "") -> str:
    """D-9: the answer to a search is one line built from the filters and the count, then one sentence of advice; the buttons follow. The
    count and the filters come from the query, never from the model. The search's adjustments and any further notes go under "Worked for"
    (see work_steps). The advice is the first note the code has (closest match, broadened trade, few phones, nobody with contacts); without one,
    the model's first sentence that carries no number and does not restate the search."""
    advice = next((str(e).strip() for e in extras if e and str(e).strip()), "")
    if not advice:
        said = [x.strip() for x in re.split(r"(?<=[.!?])\s+", str(ai_text or "")) if x.strip()]
        advice = next((x for x in said if not re.search(r"\d", x) and len(x) <= 180 and not _RESTATES.search(x)), "")
    return f"{summary}." + (f" {advice}" if advice else "")


_RESTATES = re.compile(r"\b(I (?:found|searched|looked)|here (?:are|is)|searched|SIC code|main activity|matching companies|companies (?:in|that))\b", re.I)


def work_steps(steps: List[Dict[str, Any]], changes: List[str], extras: List[str], shown: str = "") -> List[Dict[str, Any]]:
    """D-9: what was left out of the short answer goes under "Worked for": every adjustment once, in one step, and the notes not used as advice."""
    out = [s for s in steps or [] if s.get("label") != "Adjusted the search"]
    tidy = tidy_changes(changes)
    if tidy:
        out.append({"label": "Adjusted the search", "detail": "; ".join(tidy)})
    rest = [str(e).strip() for e in extras if e and str(e).strip() and str(e).strip() not in shown]
    if rest:
        out.append({"label": "Also noted", "detail": " ".join(rest)})
    return out


def thin_contacts(total: int, with_phone: Optional[int]) -> str:
    """When few of the companies found have a phone held, say so, so a short contact column is not mistaken for a broken search."""
    if not with_phone and with_phone != 0 or not total:
        return ""
    share = with_phone / total
    if share >= 0.1:
        return ""
    if not with_phone:  # "Only 0% of these..." read like a broken figure
        return "None of these has a phone number on file yet; use Get contacts on the ones you want to look them up."
    few = "Fewer than 1%" if share < 0.005 else f"Only {share:.0%}"  # 1 in 1,947 read "Only 0%", beside "1 with a phone"
    return f"{few} of these have a phone number on file; use Get contacts on the ones you want to look for the rest."
