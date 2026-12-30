"""A saved record that is a person, not a company.

A call list of contacts with no company on each row is saved by the person's own name (see the import). Such a record has no
company to look up: asking a company register or the open web about "Mayur Doshi" finds other people's pages and unrelated
businesses, so those lookups are skipped for it and only its phone and email are checked."""
from __future__ import annotations

import re
from typing import Any

# General inboxes that belong to a company, not to a named person.
_ROLE = {"info", "support", "sales", "admin", "contact", "hello", "office", "enquiries", "enquiry", "accounts", "mail", "team", "hr", "jobs",
         "careers", "marketing", "service", "bookings", "orders", "reception", "help", "general", "press", "media", "billing", "customerservice"}


def is_person(name: Any, contact_name: Any = "", domain: Any = "", website: Any = "", record: Any = "") -> bool:
    """Named for one person, with no company website and no registry record behind it. A row saved under a personal mailbox (gmail, hotmail...) is one too."""
    from app.services.send_readiness import is_webmail

    n = re.sub(r"\s+", " ", str(name or "")).strip().lower()
    c = re.sub(r"\s+", " ", str(contact_name or "")).strip().lower()
    return bool(n) and (n == c or (not c and is_webmail(n))) and not str(domain or "").strip() and not str(website or "").strip() and not str(record or "").strip()


def is_person_account(a: Any) -> bool:
    return is_person(getattr(a, "name", ""), getattr(a, "contact_name", ""), getattr(a, "domain", ""), getattr(a, "website", ""), getattr(a, "business_record_id", ""))


def is_role_inbox(email: Any) -> bool:
    local = str(email or "").split("@")[0].strip().lower()
    return bool(local) and local in _ROLE


def drop_named_emails(research: Any) -> Any:
    """A research result with every named person's email taken out: only shared inboxes (info@, sales@) stay. Names, roles and phones stay."""
    if not isinstance(research, dict):
        return research
    out = dict(research)
    if isinstance(out.get("team"), list):
        out["team"] = [{**t, "email": t.get("email") if is_role_inbox(t.get("email")) else ""} if isinstance(t, dict) else t for t in out["team"]]
    if isinstance(out.get("email_contacts"), list):
        out["email_contacts"] = [c for c in out["email_contacts"] if isinstance(c, dict) and is_role_inbox(c.get("email"))]
    if isinstance(out.get("emails"), list):
        out["emails"] = [e for e in out["emails"] if is_role_inbox(e)]
    return out

