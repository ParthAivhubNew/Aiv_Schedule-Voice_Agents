"""Words people use for the same trade, and the register's SIC codes for it.

Searching "accountancy", "accounting" or "accountants" must give the same companies. A typed word that is in a group
matches any word of the group, and any company carrying one of the group's SIC codes. Fixed list, no AI call per search.
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

# group name -> (words, SIC codes)
GROUPS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...]]] = {
    "accounting": (("accountancy", "accounting", "accountant", "accountants", "bookkeeping", "bookkeeper", "bookkeepers", "tax", "taxation"), ("69201", "69202", "69203")),
    "plumbing": (("plumber", "plumbers", "plumbing", "heating engineer", "heating engineers", "gas engineer", "gas engineers"), ("43220",)),
    "dental": (("dentist", "dentists", "dental", "dentistry", "orthodontist", "orthodontics"), ("86230",)),
    "legal": (("solicitor", "solicitors", "legal", "law firm", "conveyancing"), ("69101", "69102")),
    "electrical": (("electrician", "electricians", "electrical"), ("43210",)),
    "estate agents": (("estate agent", "estate agents", "letting agent", "letting agents", "property agent"), ("68310", "68320")),
    "hairdressing": (("hairdresser", "hairdressers", "hairdressing", "barber", "barbers", "beautician", "beauticians", "beauty salon", "beauty salons", "nail salon", "nail salons"), ("96020",)),
    "restaurants": (("restaurant", "restaurants"), ("56101",)),
    "cafes": (("cafe", "cafes", "coffee shop", "coffee shops"), ("56102",)),
    "takeaways": (("takeaway", "takeaways", "fast food"), ("56103",)),
    "architecture": (("architect", "architects", "architectural"), ("71111",)),
    "builders": (("builder", "builders", "building contractor", "construction"), ("41201", "41202", "43999")),
    "recruitment": (("recruiter", "recruiters", "recruitment", "employment agency"), ("78109", "78200")),
    "physiotherapy": (("physio", "physiotherapist", "physiotherapists", "physiotherapy"), ("86900",)),
    "roofing": (("roofer", "roofers", "roofing"), ("43910",)),
    "plastering": (("plasterer", "plasterers", "plastering"), ("43310",)),
    "joinery": (("joiner", "joiners", "carpenter", "carpenters", "joinery", "carpentry"), ("43320",)),
    "flooring": (("flooring", "floor fitter", "floor fitters", "carpet fitter", "carpet fitters"), ("43330",)),
    "painting": (("painter", "painters", "decorator", "decorators", "painting and decorating"), ("43341",)),
    "glazing": (("glazier", "glaziers", "glazing"), ("43342",)),
    "scaffolding": (("scaffolder", "scaffolders", "scaffolding"), ("43991",)),
    "landscaping": (("landscaper", "landscapers", "landscaping", "landscape gardener", "landscape gardeners", "gardener", "gardeners"), ("81300",)),
    "cleaning": (("cleaner", "cleaners", "cleaning", "cleaning company", "cleaning companies", "window cleaner", "window cleaners"), ("81210", "81221", "81222", "81229")),
    "pest control": (("pest control", "pest controller", "pest controllers"), ("81291",)),
    "veterinary": (("vet", "vets", "veterinary", "veterinarian", "veterinarians"), ("75000",)),
    "opticians": (("optician", "opticians", "optometrist", "optometrists"), ("47782",)),
    "pharmacy": (("pharmacy", "pharmacies", "chemist", "chemists"), ("47730",)),
    "fitness": (("gym", "gyms", "fitness centre", "fitness centres", "personal trainer", "personal trainers"), ("93130",)),
    "driving schools": (("driving instructor", "driving instructors", "driving school", "driving schools"), ("85530",)),
    "taxis": (("taxi", "taxis", "cab firm", "minicab", "minicabs"), ("49320",)),
    "removals": (("removals", "removal company", "removal companies", "removal firm"), ("49420",)),
    "garages": (("garage", "garages", "car mechanic", "car mechanics", "car repair"), ("45200",)),
    "insurance brokers": (("insurance broker", "insurance brokers"), ("66220",)),
    "marketing": (("marketing agency", "marketing agencies", "advertising agency", "advertising agencies"), ("73110",)),
    "photography": (("photographer", "photographers", "photography"), ("74201", "74202")),
    "catering": (("caterer", "caterers", "catering"), ("56210", "56290")),
    "pubs": (("pub", "pubs", "public house", "public houses"), ("56302",)),
    "hotels": (("hotel", "hotels"), ("55100",)),
    "care homes": (("care home", "care homes", "nursing home", "nursing homes"), ("87100", "87300")),
    "childcare": (("nursery", "nurseries", "childminder", "childminders", "day nursery"), ("88910",)),
    "florists": (("florist", "florists"), ("47760",)),
    "butchers": (("butcher", "butchers"), ("47220",)),
    "funeral directors": (("funeral director", "funeral directors", "undertaker", "undertakers"), ("96030",)),
    "software": (("software company", "software companies", "software developer", "software developers"), ("62011", "62012")),
    "it consultancy": (("it consultant", "it consultants", "it support", "it consultancy"), ("62020",)),
    "it": (("it company", "it companies", "it firm", "it firms", "it business", "it businesses", "it services", "it service", "it provider", "it providers",
            "information technology", "tech company", "tech companies"), ("62011", "62012", "62020", "62030", "62090")),
}
# How a trade is named on the chip: "Plumbers (SIC 43220)".
LABELS: Dict[str, str] = {
    "accounting": "Accountants", "plumbing": "Plumbers", "dental": "Dentists", "legal": "Solicitors", "electrical": "Electricians",
    "estate agents": "Estate agents", "hairdressing": "Hairdressers and beauty", "restaurants": "Restaurants", "cafes": "Cafes", "takeaways": "Takeaways", "architecture": "Architects",
    "builders": "Builders", "recruitment": "Recruitment agencies", "physiotherapy": "Physiotherapists", "roofing": "Roofers", "plastering": "Plasterers",
    "joinery": "Joiners and carpenters", "flooring": "Floor fitters", "painting": "Painters and decorators", "glazing": "Glaziers", "scaffolding": "Scaffolders",
    "landscaping": "Landscapers and gardeners", "cleaning": "Cleaners", "pest control": "Pest control", "veterinary": "Vets", "opticians": "Opticians",
    "pharmacy": "Pharmacies", "fitness": "Gyms and trainers", "driving schools": "Driving schools", "taxis": "Taxis", "removals": "Removals",
    "garages": "Garages", "insurance brokers": "Insurance brokers", "marketing": "Marketing agencies", "photography": "Photographers", "catering": "Caterers",
    "pubs": "Pubs", "hotels": "Hotels", "care homes": "Care homes", "childcare": "Nurseries and childminders", "florists": "Florists", "butchers": "Butchers",
    "funeral directors": "Funeral directors", "software": "Software companies", "it consultancy": "IT consultants", "it": "IT companies",
}
_BY_WORD: Dict[str, str] = {w: g for g, (words, _) in GROUPS.items() for w in words}

# The same trades as the food hygiene and care registers name them. Their records carry no SIC code (Companies House gives codes, these
# registers give a type), so a trade searched by its codes alone misses every one of them: "restaurants in Leeds" found 6 of about 1,950.
# The food register has one type for restaurants and cafes, so either trade takes it. Only types that ARE the trade: "Caring Premises"
# (also hospitals and nurseries) and "Retailers - other" (any shop) are left out.
TYPES: Dict[str, Tuple[str, ...]] = {
    "restaurants": ("Restaurant/Cafe/Canteen",),
    "cafes": ("Restaurant/Cafe/Canteen",),
    "takeaways": ("Takeaway/sandwich shop",),
    "pubs": ("Pub/bar/nightclub",),
    "hotels": ("Hotel/bed & breakfast/guest house",),
    "catering": ("Other catering premises", "Mobile caterer"),
    "care homes": ("Residential homes", "Nursing homes"),
    "dental": ("Dentist",),
}


def register_types(groups: List[str]) -> List[str]:
    """The register types of these trades, each once, in the order given."""
    return list(dict.fromkeys(t for g in groups for t in TYPES.get(g, ())))


def group_of(term: str) -> str:
    """The trade a word belongs to ("" for none): "coffee shop" -> "cafes"."""
    return _group_of(_norm(term))


def _norm(term: str) -> str:
    return re.sub(r"\s+", " ", str(term or "").strip().lower())


def _group_of(t: str) -> str:
    """The group a word belongs to. A near-miss of a longer trade word ("accoutants") counts too."""
    group = _BY_WORD.get(t)
    if group or len(t) < 6:
        return group or ""
    import difflib

    # Word by word: a misspelt word must be near the same word of the trade, and a short word must be exact. Compared as whole strings,
    # "companies" and "the companies" were near "it companies", so any message with the word "companies" in it was read as naming IT
    # companies, and a follow-up ("include the companies with no employee figure") had its own trade taken off the search.
    parts = t.split(" ")

    def close(a: str, b: str) -> bool:
        return a == b or (len(a) >= 6 and len(b) >= 6 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85)

    near = [w for w in difflib.get_close_matches(t, [w for w in _BY_WORD if len(w) >= 6], n=5, cutoff=0.85)
            if len(w.split(" ")) == len(parts) and all(close(a, b) for a, b in zip(parts, w.split(" ")))]
    return _BY_WORD[near[0]] if near else ""


def expand(term: str) -> Tuple[List[str], List[str]]:
    """(words, SIC codes) a typed term stands for: itself, plus its group when it has one."""
    t = _norm(term)
    group = _group_of(t)
    if not group:
        return [t], []
    words, sics = GROUPS[group]
    return [t] + [w for w in words if w != t], list(sics)


def groups_in(text: str) -> List[str]:
    """The trades a sentence names in the person's own words, longest wording first so "it consultancy" is not also read as a shorter one."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()) + " "
    found: List[str] = []
    for word in sorted(_BY_WORD, key=len, reverse=True):
        if f" {word} " in low:
            low = low.replace(f" {word} ", " | ")
            if _BY_WORD[word] not in found:
                found.append(_BY_WORD[word])
    return found


def sic_label(codes: List[str]) -> str:
    """The chip for a set of SIC codes: "Plumbers (SIC 43220)" when they are a trade's codes, else "SIC: 43220, 43210"."""
    have = [str(c) for c in codes or []]
    named = []
    covered: set = set()
    for group, (_words, sics) in sorted(GROUPS.items(), key=lambda g: -len(g[1][1])):  # the widest trade first: "IT companies", not its parts
        if sics and set(sics) <= set(have) and not (set(sics) <= covered):
            named.append(f"{LABELS.get(group, group.title())} (SIC {', '.join(sics)})")
            covered |= set(sics)
    rest = [c for c in have if c not in covered]
    if named and not rest:
        return " · ".join(named)
    return "SIC: " + ", ".join(have)


def words_for(codes: List[str]) -> List[str]:
    """The words for the trades a set of SIC codes stands for: 45200 gives garage, garages, car mechanic... [] when they are no trade's codes."""
    have = {str(c) for c in codes or []}
    whole = [g for g, (_w, sics) in GROUPS.items() if sics and set(sics) <= have]
    return list(dict.fromkeys(w for g in whole for w in GROUPS[g][0]))


def trade_short_name(codes: List[str]) -> str:
    """Short lowercase label for a set of SIC codes (e.g. 'restaurants' for ['56101'])."""
    have = set(str(c) for c in codes or [])
    for group, (_words, sics) in GROUPS.items():
        if sics and set(sics) == have:
            return LABELS.get(group, group).lower()
    return "SIC " + ", ".join(str(c) for c in codes or [])
