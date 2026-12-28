"""Plain names for industries, and the post headlines built from them.

Leads carry an industry as a register code ("69201"), a code with its text ("69201 - Accounting and auditing
activities") or the text alone. A headline needs the word people use: "accountants".
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from app.services.search_synonyms import GROUPS, LABELS, groups_in

Name = Tuple[str, str]  # (label on the card, the people in a headline)

# Where the search label does not read well in a headline, or covers less than the code does.
_GROUP_NAMES: Dict[str, Name] = {
    "accounting": ("Accounting", "accountants"), "hairdressing": ("Hair and beauty", "hair and beauty salons"),
    "pest control": ("Pest control", "pest control companies"), "taxis": ("Taxis", "taxi firms"), "removals": ("Removals", "removal companies"),
    "fitness": ("Fitness", "gyms and personal trainers"), "builders": ("Building", "builders"), "it": ("IT", "IT companies"),
    "it consultancy": ("IT", "IT consultants"),
}
_CODE_NAMES: Dict[str, Name] = {
    "86900": ("Health", "health services"), "86210": ("Health", "GP practices"), "86220": ("Health", "specialist clinics"),
    "88100": ("Care", "home care providers"), "93199": ("Sport", "sports businesses"), "93110": ("Sport", "sports venues"), "93120": ("Sport", "sports clubs"),
    "70229": ("Consulting", "management consultants"), "71122": ("Engineering", "engineering consultants"), "71129": ("Engineering", "engineering firms"),
    "68209": ("Property", "landlords and property companies"), "68100": ("Property", "property companies"), "41100": ("Property", "property developers"),
    "45111": ("Motor trade", "car dealers"), "45112": ("Motor trade", "used car dealers"), "49410": ("Transport", "haulage companies"),
    "47910": ("Online shops", "online shops"), "56302": ("Pubs", "pubs and bars"), "59111": ("Film and video", "video producers"),
    "85590": ("Training", "training providers"), "85600": ("Education", "education support services"), "01621": ("Farming", "farm support services"),
}
_TEXT_NAMES: List[Tuple[str, Name]] = [
    (r"human health", _CODE_NAMES["86900"]), (r"\bsport", _CODE_NAMES["93199"]), (r"management consult", _CODE_NAMES["70229"]),
    (r"development of building projects", _CODE_NAMES["41100"]), (r"used cars", _CODE_NAMES["45112"]), (r"freight transport by road", _CODE_NAMES["49410"]),
    (r"(letting|renting) and operating of own", _CODE_NAMES["68209"]), (r"domiciliary|social work .*without accommodation", _CODE_NAMES["88100"]),
]
# Catch-all codes that say nothing about what a company does, so any headline from them is empty.
_VAGUE_CODES = {"82990", "74909", "74990", "96090", "98000", "99999", "64209", "70100"}
_VAGUE_TEXT = re.compile(r"other (personal |business support |business |professional\b.*)?(service|scientific|technical).*activit|dormant|non-trading|head offices|holding compan", re.I)
_GOODS = re.compile(r"^(manufacture|wholesale|retail|sale|agents|repair)\b", re.I)
_DOERS = [(r"^manufacture of ", "makers of "), (r"^wholesale of ", "wholesalers of "), (r"^retail sale of ", "retailers of "),
          (r"^(maintenance and )?repair of ", "repairers of "), (r"^growing of ", "growers of ")]
_BY_CODE = {code: group for group, (_, codes) in reversed(list(GROUPS.items())) for code in codes}


def split_industry(raw: str) -> Tuple[str, str]:
    """(code, text) of a saved industry; either can be empty. Only the first of several is read."""
    first = re.split(r"\s*[|;]\s*", (raw or "").strip())[0]
    m = re.match(r"^(\d{4,5})\b\s*[-:–]?\s*(.*)$", first)
    return (m.group(1).zfill(5), m.group(2).strip()) if m else ("", first)


def _group_name(group: str) -> Name:
    label = LABELS.get(group, group.capitalize())
    return _GROUP_NAMES.get(group) or (label, label[0].lower() + label[1:])


def _tidy(text: str) -> str:
    for cut in (" n.e.c", " not elsewhere", ", except", " (", " except ", ";"):
        text = text.split(cut)[0]
    return re.sub(r"\s+activities$", "", text.strip(" .,"), flags=re.I)[:60].strip(" ,")


def needs_text(raw: str) -> bool:
    """A bare code this list has no plain name for: its wording has to come from the register."""
    code, text = split_industry(raw)
    return bool(code) and not text and code not in _VAGUE_CODES and code not in _CODE_NAMES and code not in _BY_CODE


def plain_industry(raw: str, text: str = "") -> Optional[Name]:
    """What people call this industry, or None when it says nothing usable. `text` is the register's wording for a bare code."""
    code, own = split_industry(raw)
    text = own or text
    if code in _VAGUE_CODES or (not code and _VAGUE_TEXT.search(text)):
        return None
    if code in _CODE_NAMES:
        return _CODE_NAMES[code]
    if code in _BY_CODE:
        return _group_name(_BY_CODE[code])
    if _VAGUE_TEXT.search(text):
        return None
    if not _GOODS.match(text):
        hit = next((name for pattern, name in _TEXT_NAMES if re.search(pattern, text, re.I)), None)
        group = "" if hit else next(iter(groups_in(text)), "")
        if hit or group:
            return hit or _group_name(group)
    tidy = _tidy(text)
    if not tidy or re.search(r"\d{4,}", tidy):
        return None
    low = tidy if tidy[:2].isupper() else tidy[0].lower() + tidy[1:]
    for pattern, doer in _DOERS:
        if re.match(pattern, low):
            return tidy[0].upper() + tidy[1:], re.sub(pattern, doer, low)
    return tidy[0].upper() + tidy[1:], f"{low} businesses"


# Headlines that state no fact about the company, so the AI has to fill them from the real profile.
SECTOR_IDEAS = [
    "What {s}{where} ask us most",
    "3 things {s} get wrong about following up with customers",
    "A short checklist for {s}{where}",
    "Questions {s} should ask before choosing a supplier",
    "How we help {s}{where}",
]
TOWN_IDEAS = ["Working with businesses in {t}", "What businesses in {t} ask us most"]
