"""Sections, access levels and roles (AIV style).

Every screen of the app belongs to a section. A role gives each section one of three levels:
none (hidden), view (read only) or full (read and change). A user can hold several roles and
can also get a level for one section directly (for example an admin sharing Analytics with one
person); the highest level wins. Admin roles get full access to everything.

The API is protected by path: each request path maps to a section, GET/HEAD need "view" and
every other method needs "full". Paths that are not listed only need a signed-in user.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

NONE, VIEW, FULL = "none", "view", "full"
LEVELS = (NONE, VIEW, FULL)
_RANK = {NONE: 0, VIEW: 1, FULL: 2}

# key, label, group, description
SECTIONS: List[Tuple[str, str, str, str]] = [
    ("calling", "Calling", "Voice", "Contact lists, dialling, live calls, call history, schedule and AI templates."),
    ("analytics", "Analytics", "Voice", "Call and meeting results, trends and team performance."),
    ("scheduler", "Social", "Social", "Planning, writing, approving and publishing social posts."),
    ("leadgen", "Leads", "Leads & email", "Finding and enriching companies and contacts."),
    ("email", "Email outreach", "Leads & email", "Email campaigns and sequences."),
    ("calcom", "Meetings & calendar", "Meetings", "Booking pages, event types and bookings."),
    ("company", "Company profile", "Settings", "Company details, services, FAQs and knowledge sources."),
    ("connections", "Connections & AI", "Settings", "Phone, AI and provider accounts and keys."),
    ("team", "Users & roles", "Settings", "Adding users, roles and who can see what."),
]
SECTION_KEYS = [s[0] for s in SECTIONS]

# Starter roles made for every organisation. Admin-only sections stay "none" for other roles
# until an admin shares them.
# The starter role that used to be called "Operator". Old labels on a person still point at it.
DEFAULT_ROLE = "Membership advisor"
LEGACY_ROLE_NAMES = {"operator": DEFAULT_ROLE}
# Plan 17 (workstream D): sees the activity and lists of the advisors they manage (operator_data_scope.manager_id), and changes nothing.
# Leads "view" means every POST, PUT, PATCH and DELETE under /territory is refused by the path rule below; the territory routes check again.
REGIONAL_MANAGER = "Regional manager"

SYSTEM_ROLES: Dict[str, Dict] = {
    "Admin": {
        "is_admin": True,
        "description": "Full access to everything, including users, roles and keys.",
        "levels": {k: FULL for k in SECTION_KEYS},
    },
    "Manager": {
        "is_admin": False,
        "description": "Runs campaigns and approves posts. No users, roles or keys.",
        "levels": {
            "calling": FULL, "analytics": NONE, "process_logs": NONE, "scheduler": FULL,
            "leadgen": FULL, "email": FULL, "calcom": FULL, "company": FULL,
            "connections": VIEW, "team": NONE,
        },
    },
    "Membership advisor": {
        "is_admin": False,
        "description": "Makes calls and drafts posts.",
        "levels": {
            "calling": FULL, "analytics": NONE, "process_logs": NONE, "scheduler": FULL,
            "leadgen": FULL, "email": FULL, "calcom": FULL, "company": VIEW,
            "connections": VIEW, "team": NONE,
        },
    },
    REGIONAL_MANAGER: {
        "is_admin": False,
        "description": "Sees their advisors' activity and lists. View only.",
        "levels": {**{k: NONE for k in SECTION_KEYS}, "leadgen": VIEW},
    },
    "Viewer": {
        "is_admin": False,
        "description": "Can look but not change anything.",
        "levels": {
            "calling": VIEW, "analytics": NONE, "process_logs": NONE, "scheduler": VIEW,
            "leadgen": VIEW, "email": VIEW, "calcom": VIEW, "company": VIEW,
            "connections": NONE, "team": NONE,
        },
    },
}


def is_regional_manager(role_name: Optional[str]) -> bool:
    return str(role_name or "").strip().lower() == REGIONAL_MANAGER.lower()


def only_regional_manager(role_names: Iterable[str], is_admin: bool = False) -> bool:
    """True for a person whose every role is Regional manager: they land on Team activity and see no Find Leads, Lists or My territory actions."""
    names = [n for n in role_names if str(n or "").strip()]
    return not is_admin and bool(names) and all(is_regional_manager(n) for n in names)


def rank(level: Optional[str]) -> int:
    return _RANK.get(level or NONE, 0)


def clean_level(level: Optional[str]) -> str:
    level = str(level or "").lower().strip()
    return level if level in _RANK else NONE


def merge(levels: Iterable[Dict[str, str]], is_admin: bool = False) -> Dict[str, str]:
    """Highest level per section across roles and direct grants."""
    if is_admin:
        return {k: FULL for k in SECTION_KEYS}
    out = {k: NONE for k in SECTION_KEYS}
    for lv in levels:
        for key, level in (lv or {}).items():
            if key in out and rank(level) > rank(out[key]):
                out[key] = clean_level(level)
    return out


def allows(perms: Dict[str, str], section: str, need: str) -> bool:
    return rank(perms.get(section)) >= rank(need)


# ── Path → section ─────────────────────────────────────────────────────────
# First match wins. None = any signed-in user. "admin" = admins only.
_PATH_RULES: List[Tuple[re.Pattern, Optional[str]]] = [
    (re.compile(r"^/auth/(me|me/notifications|logout|change-password|onboarding|session-policy)$"), None),
    (re.compile(r"^/auth/"), "team"),
    (re.compile(r"^/credits"), None),
    (re.compile(r"^/billing/"), None),  # admins only; checked in the handlers
    (re.compile(r"^/telnyx/"), None),  # admins only; checked in the handlers
    (re.compile(r"^/wa/"), "calling"),  # admins and platform staff; checked in the handlers
    (re.compile(r"^/analytics/usage$"), None),  # plugin hub usage cards
    (re.compile(r"^/analytics"), "analytics"),
    (re.compile(r"^/logs"), "process_logs"),
    (re.compile(r"^/enrichment/copilot-chat$"), None),  # shared AI chat used by every plugin
    (re.compile(r"^/enrichment/chats/voice_assistant(_memory)?(/|$)"), "calling"),  # the Voice assistant's saved chats and memory
    (re.compile(r"^/enrichment/chats/social_assistant(_memory)?(/|$)"), "scheduler"),
    (re.compile(r"^/enrichment"), "leadgen"),
    (re.compile(r"^/leads(/|$)"), "leadgen"),
    (re.compile(r"^/exports(/|$)"), "leadgen"),  # downloads follow the Leads section; the handlers add the per-user export switch
    (re.compile(r"^/org/data-access(/|$)"), "team"),  # per-user areas and switches: Users & roles (handlers also require an admin)
    (re.compile(r"^/org/exclusions(/|$)"), "team"),  # the organisation's exclusion list: Users & roles (handlers also require an admin)
    (re.compile(r"^/org/auto-tps$"), None),  # phone screening switch: admins only, checked in the handlers
    (re.compile(r"^/org/activity$"), "team"),  # admin activity history: Users & roles (the handler also requires an admin)
    (re.compile(r"^/inbound(/|$)"), "leadgen"),
    (re.compile(r"^/site/call-questions$"), "analytics"),  # shown on Call stats
    (re.compile(r"^/site(/|$)"), "leadgen"),  # website visitors: the names of people who were emailed
    (re.compile(r"^/territory(/|$)"), None),  # My territory: any signed-in person, whatever their role; the handlers keep each to their own territory
    (re.compile(r"^/team/activity(\.csv|/items)?$"), None),  # My activity / Team activity: reading only; the handler gives an advisor their own row only
    (re.compile(r"^/human-calls(/|$)"), "calling"),
    (re.compile(r"^/voice/call-permissions(/|$)"), "calling"),
    (re.compile(r"^/jobs(/|$)"), None),  # filtered inside by what the organisation has bought
    (re.compile(r"^/scheduler"), "scheduler"),
    (re.compile(r"^/agent/"), None),  # a person's own plans: the handlers check each step against what they may use
    (re.compile(r"^/assistant/feedback(/|$)"), None),  # a rating on any assistant answer; the caller is already signed in
    (re.compile(r"^/assistant/voice(/|$)"), "calling"),
    (re.compile(r"^/assistant/social(/|$)"), "scheduler"),
    (re.compile(r"^/email/u/"), None),  # unsubscribe links (public; signed)
    (re.compile(r"^/legal/"), None),  # public notice and opt-out pages
    (re.compile(r"^/docs/partners"), None),  # public partner guides
    (re.compile(r"^/email"), "email"),
    (re.compile(r"^/journeys(/|$)"), "email"),  # a journey sends email, so it follows the email section
    (re.compile(r"^/calcom"), "calcom"),
    (re.compile(r"^/profile/org$"), "company"),
    (re.compile(r"^/profile/notifications$"), None),
    (re.compile(r"^/profile"), "company"),
    # Working together (Lead Gen + Voice + Social). Reading what is available is open to every signed-in user;
    # the screens and handlers ask for the section of whatever they show.
    (re.compile(r"^/together/(availability|leads|pipeline|next-actions|agenda|agenda-month|calendar|search|inbox|checklist|weekly-summary)$"), None),
    (re.compile(r"^/together/my-workflows(/|$)"), "leadgen"),  # an advisor's own workflows: the handler needs a territory and keeps them to its own steps
    (re.compile(r"^/together/(rules|workflows|workflow-runs|backfill|weekly-summary/send|failed-events|advisor-workflows)"), "company"),
    (re.compile(r"^/compliance/"), "company"),
    (re.compile(r"^/contacts/"), "leadgen"),
    (re.compile(r"^/social/"), "scheduler"),
    (re.compile(r"^/connections"), "connections"),
    (re.compile(r"^/numbers"), "connections"),  # reading the list is open to every signed-in user
    (re.compile(r"^/voice-studio(/|$)"), "calling"),  # company rules: admins, checked in the handler
    (re.compile(r"^/(calls|prospects|missions|schedule|meetings|conversation-templates|voices|livekit|"
                r"telnyx-assistant|custom-voice|vapi|retell|diagnostics|sip-webhook|sip)(/|$)"), "calling"),
]

# Reading these is needed by every plugin (company name, AI keys status, timezone), so a GET
# only needs a signed-in user; changing them still needs the section.
_OPEN_READ = {"company", "connections"}


def section_for(api_path: str) -> Tuple[bool, Optional[str]]:
    """(matched, section) for a path relative to /api (e.g. "/calls/live")."""
    for pattern, section in _PATH_RULES:
        if pattern.search(api_path):
            return True, section
    return False, None


def required(api_path: str, method: str) -> Optional[Tuple[str, str]]:
    """(section, level) the request needs, or None when being signed in is enough."""
    matched, section = section_for(api_path)
    if not matched or not section:
        return None
    read = method.upper() in ("GET", "HEAD", "OPTIONS")
    if read and section in _OPEN_READ:
        return None
    return section, (VIEW if read else FULL)
