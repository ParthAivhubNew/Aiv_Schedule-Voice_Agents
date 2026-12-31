"""Is this web page, or this whole website, about the company that was looked up?

A search answers with whatever it likes: its own maker's site, a firm with a similar name, a page that lists many. Nothing from a page is used
(summary, phones, emails, social pages, people) until the page shows it is about this company."""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from app.services import guardrail as G

_LEGAL = {"ltd", "limited", "plc", "llp", "lp", "cic", "cio", "inc", "llc", "the"}
_TAIL = {"services", "service", "group", "holdings", "company", "co", "uk"}
# Addresses people type as an example. Compared whole: a real firm's address may contain these words.
PLACEHOLDER_DOMAINS = frozenset({"company.com", "yourcompany.com", "example.com", "example.co.uk", "example.org", "domain.com", "yourdomain.com",
                                 "email.com", "test.com", "website.com", "yourwebsite.com"})


def name_words(name: str) -> list:
    text = re.sub(r"['’]", "", str(name or "").lower()).replace("&", " and ")
    return [w for w in re.findall(r"[a-z0-9]+", text) if w not in _LEGAL]


def _names(name: str) -> list:
    words = name_words(name)
    out = [words] if words else []
    short = list(words)
    while len(short) > 2 and short[-1] in _TAIL:
        short = short[:-1]
        out.append(list(short))
    return out


def names_company(name: str, text: str) -> bool:
    """The company's name is written in the text, however it is spaced or hyphenated. "Specialist facilities" is not "Hi-Spec Facilities"."""
    flat = re.sub(r"['’]", "", str(text or "").lower()).replace("&", " and ")
    return any(re.search(r"(?<![a-z0-9])" + r"[\W_]*".join(map(re.escape, words)) + r"(?![a-z0-9])", flat) for words in _names(name))


def domain_fits(domain: str, name: str) -> bool:
    """The domain is the company's name or the start of it: hispecservices.co.uk for Hi-Spec Facilities Services, ao.com for AO World."""
    domain = G.registered_domain(domain)
    if not domain or G.domain_matches_name(domain, name):
        return bool(domain)
    label, words = domain.split(".")[0].replace("-", ""), name_words(name)
    short = re.sub("(" + "|".join(sorted(_TAIL | _LEGAL, key=len, reverse=True)) + ")+$", "", label)
    starts = ["".join(words[:n]) for n in range(1, len(words) + 1)]
    return label in starts or short in starts[1:]


def sites_named(text: str) -> list:
    """The websites a directory page states for a company ("Website: www.acme.co.uk"), as plain domains."""
    found = re.findall(r"website\W*(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+[a-z]{2,})", str(text or ""), re.I)
    return list(dict.fromkeys(d for d in (G.registered_domain(f.lower()) for f in found) if d))


def is_own_site(name: str, url: str, text: str, *, postcode: str = "", place: str = "", number: str = "", vouched: bool = False) -> bool:
    """The website belongs to the company: it shows its company number, or its name with its postcode, town or a matching address.
    `vouched`: a page showing the company's number states this site, so an office in another town does not count against it."""
    from app.services.site_check import is_listing_host

    if not url or is_listing_host(url, name):
        return False
    if number and G.company_number_in(number, text):
        return True
    if vouched and domain_fits(url, name) and text.strip():
        return True
    if G._conflicts(text, postcode, place):
        return False
    here = bool(postcode or place) and G._place_hit(text, postcode, place)
    looks = G.domain_matches_name(G.registered_domain(url), name)
    return (names_company(name, text) and (here or looks)) or (looks and here)


def is_about(name: str, result: Dict[str, Any], *, postcode: str = "", place: str = "") -> bool:
    """A search result that names the company and does not place it somewhere else."""
    text = f"{result.get('title') or ''} {result.get('snippet') or ''}"
    return names_company(name, text) and not G._conflicts(text, postcode, place)


def usable_email(email: str, page_url: str = "", own: bool = False) -> bool:
    """False for an example address, and for the publisher's own address on a page that only mentions the company."""
    domain = str(email or "").rpartition("@")[2].lower()
    if not domain or domain in PLACEHOLDER_DOMAINS:
        return False
    return own or not page_url or G.registered_domain(domain) != G.registered_domain(page_url)


def proven(research: Optional[Dict[str, Any]]) -> bool:
    """Research run since pages are checked against the company. Older research may describe another business, so it is not repeated to anyone."""
    return isinstance(research, dict) and bool(research.get("proven"))


def usable(research: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The research as screens and other systems get it: older, unchecked research is only marked as such."""
    if not research:
        return None
    return research if proven(research) else {"proven": False}


def researched(acc: Any) -> bool:
    """A web search already ran and its result can be used. A result from before pages were checked is searched again."""
    research = getattr(acc, "research", None)
    return bool(getattr(acc, "researched_at", None)) and (not research or proven(research))
