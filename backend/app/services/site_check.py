"""Is this address plausibly a company's own website?

A web lookup can come back with a page ABOUT a company (the food hygiene ratings site for a cafe, the company register,
a directory, a social page) instead of its own site. Those are never shown as "the website": a registry or directory host
is refused outright, and a site found on the open web must also look like it belongs to the company (its name shares a
real word with the company's, or the other way round)."""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse

# Public registers and rating sites: they list the company, they are not the company.
_REGISTRY_HOSTS = (
    "food.gov.uk", "ratings.food.gov.uk", "companieshouse.gov.uk", "company-information.service.gov.uk", "charitycommission.gov.uk",
    "cqc.org.uk", "ofsted.gov.uk", "gov.uk", "nhs.uk", "fsa.gov.uk", "tax.service", "find-and-update",
    "opencharities", "charitychoice", "gias", "get-information-schools", "compare-school-performance",
)
_GENERIC = {"the", "and", "ltd", "limited", "plc", "llp", "company", "group", "holdings", "services", "service", "uk", "co", "of", "for", "trading", "t/a"}


def _host(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else "https://" + raw)
    return (parsed.hostname or "").lower().removeprefix("www.")


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _tokens(name: str) -> list:
    return [w for w in re.findall(r"[a-z0-9]{3,}", str(name or "").lower()) if w not in _GENERIC]


def is_listing_host(url: str, name: str = "") -> bool:
    """True for a register, rating site, directory, search or social page (never a company's own site)."""
    from app.services.enrichment_service import _DIRECTORY_HOSTS, _JUNK_WEB_HOSTS, host_listed

    host = _host(url)
    if not host:
        return True
    if host_listed(host, _DIRECTORY_HOSTS) or host_listed(host, _JUNK_WEB_HOSTS):
        return True
    from app.services import listing_pages

    # "gov.uk" stays with the registry rule below, which lets a council's own site through
    if any(host == d or host.endswith("." + d) for d in listing_pages.hosts() if d != "gov.uk"):
        return True
    for bad in _REGISTRY_HOSTS:
        if host == bad or host.endswith("." + bad) or (bad.count(".") == 0 and bad in host):
            # A council or public body can have a gov.uk site of its own.
            return not (bad == "gov.uk" and re.search(r"council|borough|county|district|parish", str(name or ""), re.I))
    return False


def plausible_site(name: str, url: str, *, strict: bool = True) -> bool:
    """strict=True for an address found on the open web: also needs the company's name in it (or it in the name)."""
    if not url or is_listing_host(url, name):
        return False
    if not strict:
        return True
    host = _host(url)
    label = host.split(".")[0] if host.count(".") else host
    site = _squash(label)
    words = _tokens(name)
    squashed_name = _squash(name)
    if not site or not words:
        return bool(site)
    need = 4 if len(words) > 1 else 3
    if any(len(w) >= need and w in site for w in words):
        return True
    if len(site) >= 5 and site in squashed_name:
        return True
    initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", str(name or "").lower()) if w not in _GENERIC)
    return len(initials) >= 3 and site.startswith(initials)


_UNITS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_TENS = {"twenty": "2", "thirty": "3", "forty": "4", "fifty": "5", "sixty": "6", "seventy": "7", "eighty": "8", "ninety": "9"}
_TENS_UNITS = re.compile("(" + "|".join(_TENS) + ")(" + "|".join(_UNITS) + ")")
_NUMWORD = re.compile("|".join(sorted([*_TENS, *_UNITS, "zero", "ten"], key=len, reverse=True)))


def _digits_form(squashed: str) -> str:
    """A squashed name with its number words written as digits: fiftythreetwo -> 532, 53two -> 532, so "Fifty Three Two" and "53two" meet."""
    out = _TENS_UNITS.sub(lambda m: _TENS[m.group(1)] + _UNITS[m.group(2)], squashed)
    return _NUMWORD.sub(lambda m: {**_TENS, **_UNITS, "zero": "0", "ten": "10"}[m.group(0)] if m.group(0) not in _TENS else _TENS[m.group(0)] + "0", out)


def same_business(ours: str, theirs: str) -> bool:
    """Is the business a search returned the company we asked about? Every real word of the shorter name must be in the other
    name, with at most one extra word ("Teddy Bears Pre-School" and "Teddybears Pre-School" match, even though one is split and
    the other run together). A different business that shares one word ("Be Sweet" and "Sweet Dreams Bakery") does not, so the
    top search hit is never taken just because it is first."""
    a, b = _squash(ours), _squash(theirs)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    da, db_ = _digits_form(a), _digits_form(b)
    if (da != a or db_ != b) and (da in db_ or db_ in da):
        return True
    wa, wb = _tokens(ours), _tokens(theirs)
    if not wa or not wb:
        return False
    small, big, sq_small, sq_big = (wa, wb, a, b) if len(wa) <= len(wb) else (wb, wa, b, a)
    if not all(w in sq_big for w in small):
        return False
    return len([w for w in big if w not in sq_small]) <= 1


def clean(name: str, url: str, *, strict: bool = True) -> Optional[str]:
    return url if plausible_site(name, url, strict=strict) else None
