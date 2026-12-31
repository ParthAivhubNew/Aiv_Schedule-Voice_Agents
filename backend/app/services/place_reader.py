"""Reads the places in a search sentence and decides, in code, what each one means (D-19). One set of rules for every place:

- a place named with the one it sits in ("Langley, Slough", "Headingley in Leeds") is that one area, never the whole town as well;
- places joined with "and" or "or" are each searched;
- a name several places share is settled by the other places in the sentence, or asked about;
- an area we do not know is asked about before the whole town is searched."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.services import places as P

_LEAD = re.compile(r"\b(?:in|at|across|around|from|within|throughout)\s+(?:the\s+)?(?:area\s+of\s+|town\s+of\s+|city\s+of\s+)?(?=[a-z])", re.I)
_LINK = re.compile(r"\s*(?:,\s*(?:and|or|&)\s+|,\s*|\s(?:and|or|plus)\s+|\s*&\s*|\s*/\s*|\s*\(\s*|\s(?:area\s+)?(?:in|of|near)\s+(?:the\s+)?|\s+)", re.I)
_JOINS = re.compile(r"\b(?:and|or|plus)\b|[&/]", re.I)
_NOT_HERE = re.compile(r"(?:\b(?:not|outside|except|excluding|exclude|without|apart from|other than|leave out|avoid)\b[^,.;]{0,25}|\b(?:miles?|km|minutes?)\s+(?:of|from)?\s*)$", re.I)
_DISTRICT = re.compile(r"[A-Z]{1,2}\d{1,2}[A-Z]?\b(?!\s*\d)", re.I)
_WORD = re.compile(r"[^\W\d_][\w'’.\-]*")
_STOP = frozenset("with that who which where under over less fewer more than at least up to and or but not in on for from by of the a an all any only having has have "
                  "is are employing employs please show find give list my our their near around within based businesses business companies company firms".split())
_ALSO = re.compile(r"\b(?:also|add|as well|too|plus)\b", re.I)
_ANYWHERE = re.compile(r"\b(?:anywhere|nationwide|whole (?:uk|country)|all of the uk|across the uk|my territory)\b", re.I)
_COUNTRIES = frozenset({"england", "scotland", "wales", "northern ireland"})
SETTLE_M = 8000  # "Langley and Colnbrook": the Langley this close to Colnbrook is the one meant
MOST_CHOICES = 6


@dataclass
class _Named:
    text: str
    start: int
    end: int
    joined: bool = False  # "and" or "or" comes just before it: one more place, not where the last one is
    trusted: bool = False  # the AI also read it as a place, or it is one we would know anywhere
    used: bool = False  # it only says where another place is


@dataclass
class Read:
    message: str  # the sentence without the words that only say where an area is
    clarify: Optional[Dict[str, Any]] = None
    change: str = ""


def _match_at(text: str, at: int) -> int:
    """Where the longest place name starting here ends; `at` when there is none."""
    m = _DISTRICT.match(text, at)
    if m:
        return m.end()
    ends, pos = [], at
    for _ in range(5):
        w = _WORD.match(text, pos)
        if not w:
            break
        ends.append(w.end())
        gap = re.match(r"[ \-]+", text[w.end():])
        if not gap:
            break
        pos = w.end() + gap.end()
    for end in reversed(ends):
        name = text[at:end]
        if P.key(name) not in _STOP and (P.named(name) or P.is_wider(name)):
            return end
    return at


def _find(message: str, model_places: List[str]) -> List[_Named]:
    found: Dict[int, _Named] = {}
    known = {P.key(t) for t in model_places}
    for lead in _LEAD.finditer(message):
        if _NOT_HERE.search(message[:lead.start()] + " "):
            continue
        at, joined = lead.end(), False
        the = message[:at].lower().rfind("the ", lead.start())
        if the > 0 and P.key(message[the:_match_at(message, the)]).startswith("the "):  # a place called "The Village"
            at = the
        while at < len(message):
            end = _match_at(message, at)
            if end == at:
                unknown = re.match(r"[^\W\d_][^,.;()\d]*?(?=\s*,)", message[at:])
                if not unknown or found.get(at) or len(unknown.group(0).split()) > 4:
                    break
                end = at + unknown.end()
            name = message[at:end]
            found.setdefault(at, _Named(name, at, end, joined, P.key(name) in known or P.is_wider(name) or bool(_DISTRICT.fullmatch(name))))
            link = _LINK.match(message, end)
            if not link:
                break
            at, joined = link.end(), bool(_JOINS.search(link.group(0)))
    for t in model_places:
        words = r"[\W_]+".join(re.escape(w) for w in re.findall(r"\w+", t))
        for m in re.finditer(rf"(?<!\w){words}(?!\w)", message, re.I) if words else ():
            if any(n.start < m.end() and m.start() < n.end for n in found.values()) or _NOT_HERE.search(message[:m.start()]):
                continue
            found[m.start()] = _Named(m.group(0), m.start(), m.end(), bool(_JOINS.search(message[max(0, m.start() - 5):m.start()])), True)
    return [found[k] for k in sorted(found)]


def _where(n: _Named, every: List[_Named]) -> Optional[_Named]:
    """The name that says where `n` is: "Slough" in "Langley, Slough", "Slough, Langley" and "Langley and Colnbrook, Slough"."""
    i = every.index(n)
    after = [m for m in every[i + 1:] if not m.joined]
    before = [every[i - 1]] if i and not n.joined else []
    return next((m for m in after + before if P.within(n.text, m.text)), None)


def _swap(message: str, start: int, end: int, new: str) -> str:
    return message[:start] + new + message[end:]


def _ask_which(message: str, n: _Named, options: List[P.Place], end: int = 0) -> Dict[str, Any]:
    labels = list(dict.fromkeys(P.label(p) for p in options))
    more = len(labels) - MOST_CHOICES
    labels = labels[:MOST_CHOICES]
    question = f"Which {n.text.title()}?" + (f" There are {more} more: type the town or county after it if yours is not here." if more > 0 else "")
    return {"question": question, "options": labels, "prompts": [_swap(message, n.start, end or n.end, x) for x in labels]}


def _ask_unknown(message: str, n: _Named, town: _Named) -> Dict[str, Any]:
    close = P.close_to(n.text, town.text)
    elsewhere = P.choices(n.text)
    both = f"{P.label(elsewhere[0])} and {town.text}" if len(elsewhere) == 1 else ""
    new = ([P.label(close)] if close else []) + ([both] if both else []) + [town.text]
    options = new[:-1] + [f"All of {town.text}"]
    prompts = [_swap(message, n.start, town.end, x) for x in new]
    return {"question": f'I do not know an area called "{n.text}" in {town.text}. ' + (f"Did you mean {close.name}?" if close else f"Should I search all of {town.text}?"),
            "options": options, "prompts": prompts}


def _too_wide(name: str) -> bool:
    """A county or country that shares its name with a hamlet: "in Kent" is never the Kent in the New Forest."""
    from app.services.search_guard import COUNTIES

    return P.key(name) in _COUNTRIES or (P.key(name) in COUNTIES and not any(p.is_town for p in P.choices(name)))


def _one_town(name: str) -> bool:
    """A name that means one town, searched as the town it is: "Slough", "Leeds", "Brighton"."""
    options = P.choices(name)
    towns = [p for p in options if p.is_town]
    return not any(p.kind == "borough" for p in options) and (len(towns) == 1 or not towns and P.is_town(name))


def read(message: str, filters: Dict[str, Any], current: Dict[str, Any]) -> Read:
    """Sets `areas` and tidies `towns` in the filters."""
    filters.pop("areas", None)
    towns = [str(t) for t in filters.get("towns") or [] if P.key(t) not in _COUNTRIES]  # no record is filed under a country as its town
    _keep(filters, "towns", towns)
    councils = [str(t) for t in filters.get("local_authorities") or []]
    every = _find(message, towns + councils)
    if not every:
        _from_earlier(filters, towns)
        return Read(message)
    trade = {w for k in ("sector", "keyword") for t in filters.get(k) or [] for w in P.key(t).split()}
    areas: List[str] = []
    turned: List[str] = []  # names now searched as an area
    plain: List[str] = []  # towns whose county or city was only said to place them
    waiting: List[_Named] = []
    settled: List[P.Place] = []
    for n in every:
        if _DISTRICT.fullmatch(n.text) or (P.is_wider(n.text) and not P.named(n.text)):
            continue
        where = _where(n, every)
        if n.used and not (where and where.start > n.start):
            continue
        if where is None and _too_wide(n.text):
            continue
        if where is None and not P.is_town(n.text):
            i = every.index(n)
            town = every[i + 1] if i + 1 < len(every) and not every[i + 1].joined else None
            is_place = n.trusted or (n.text[:1].isupper() and not set(P.key(n.text).split()) & trade)
            if town and town.trusted and is_place and P.is_town(town.text):
                return Read(message, _ask_unknown(message, n, town))
            if not P.named(n.text):
                continue
        if where is not None:
            hits = P.within(n.text, where.text)
            hits = [p for p in hits if P.key(P.label(p)) == P.key(f"{p.name} {where.text}")][:1] or hits
            where.used = True
            if _one_town(n.text) and hits[0] == P.choices(n.text)[0]:
                settled.append(hits[0])  # "Reading, Berkshire": an ordinary town search
                plain.append(n.text)
            elif len(hits) == 1 or (hits[0].is_town and not hits[1].is_town):
                settled.append(hits[0])
                areas.append(P.label(hits[0]))
                turned.append(P.key(n.text))
            else:
                nearest = every.index(where) == every.index(n) + 1
                return Read(message, _ask_which(message, n, hits, where.end if nearest else 0))
            continue
        if not n.trusted:
            continue
        options = P.choices(n.text)
        if _one_town(n.text):
            settled += options[:1]
        elif len(options) == 1:
            settled.append(options[0])
            areas.append(P.label(options[0]))
            turned.append(P.key(n.text))
        else:
            waiting.append(n)
    for n in waiting:
        if n.used:
            continue
        options = [p for p in P.choices(n.text) if p.is_town or p.kind == "borough"] or P.choices(n.text)
        close = [p for p in P.choices(n.text) if any(P.gap_m(q, p.lat, p.lng) <= SETTLE_M for q in settled)]
        if len(close) != 1:
            return Read(message, _ask_which(message, n, options))
        areas.append(P.label(close[0]))
        turned.append(P.key(n.text))
    used = [n for n in every if n.used and P.key(n.text) not in turned]
    said = message
    for n in sorted(used, key=lambda n: -n.start):
        said = _swap(said, n.start, n.end, "")
    gone = set(turned) | {P.key(n.text) for n in used}
    if gone:
        left = [t for t in towns if P.key(t) not in gone]
        _keep(filters, "towns", left + [t for t in plain if P.key(t) not in {P.key(x) for x in left} | gone])
        _keep(filters, "local_authorities", [t for t in councils if P.key(t) not in gone])
    if not areas:
        return Read(said)
    typed = {P.key(n.text) for n in every}
    _keep(filters, "towns", [t for t in filters.get("towns") or [] if P.key(t) in typed])
    _keep(filters, "local_authorities", [t for t in filters.get("local_authorities") or [] if P.key(t) in typed])
    districts = {P.key(n.text) for n in used if _DISTRICT.fullmatch(n.text)}
    low = re.sub(r"\s+", "", message.lower())
    _keep(filters, "postcode_prefixes", [p for p in filters.get("postcode_prefixes") or []
                                         if P.key(p) not in districts and re.sub(r"\s+", "", str(p).lower()) in low])
    if _ALSO.search(message):
        areas = list(current.get("areas") or []) + areas
    filters["areas"] = list(dict.fromkeys(areas))
    return Read(said, change=f"Searched {' and '.join(filters['areas'])} by the postcodes in the area, so its edges are approximate")


def _from_earlier(filters: Dict[str, Any], towns: List[str]) -> None:
    """The sentence names no place, so the AI took these from an earlier message ("Langley, Slough", then "plumbers"): one inside another is
    still that one area."""
    areas, gone = [], set()
    for t in towns:
        for other in towns:
            hits = [] if other == t or _one_town(t) else P.within(t, other)
            if len(hits) == 1:
                areas.append(P.label(hits[0]))
                gone |= {P.key(t), P.key(other)}
                break
    if areas:
        filters["areas"] = areas
        _keep(filters, "towns", [t for t in towns if P.key(t) not in gone])


def keep_on_screen(message: str, filters: Dict[str, Any], current: Dict[str, Any]) -> None:
    """A follow-up that names no place ("only ones with a phone") keeps the area on screen. The AI may hand it back as two towns."""
    on = [str(a) for a in current.get("areas") or []]
    if not on or filters.get("areas") or _ANYWHERE.search(message):
        return
    parts = {P.key(x) for a in on for x in a.split(",")}
    towns = [str(t) for t in filters.get("towns") or []]
    before = {P.key(t) for t in current.get("towns") or []}
    if _find(message, towns) or any(P.key(t) not in parts | before for t in towns):
        return
    if any(filters.get(k) and filters.get(k) != current.get(k) for k in ("postcode_prefixes", "local_authorities", "near")):
        return
    _keep(filters, "towns", [t for t in towns if P.key(t) in before])
    filters["areas"] = on


def _keep(filters: Dict[str, Any], name: str, values: List[Any]) -> None:
    if values:
        filters[name] = values
    else:
        filters.pop(name, None)
