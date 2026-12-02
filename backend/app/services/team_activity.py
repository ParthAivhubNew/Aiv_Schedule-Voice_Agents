"""The Regional manager's view of their advisors (plan 17, workstream D).

D2, view only on the server: a regional manager may look at an advisor's territory but never log, contact or change anything there. The path
rule in core/permissions.py already refuses every write under /territory to the Regional manager role (Leads "view"). `write_guard` is the
second check, for the territory write routes: someone who is not an administrator writes only in their own territory, whatever their role
says, so a custom role with Leads "full" can't write for an advisor either. Administrators keep writing (decision D1).
"""
from __future__ import annotations

from typing import Any, Dict

VIEW_ONLY = "View only. You can see this advisor's activity and list, but can't log, contact or change anything for them."


class ViewOnly(Exception):
    status = 403
    detail = VIEW_ONLY


def write_guard(ctx: Dict[str, Any], terr: Dict[str, Any]) -> None:
    """Raise ViewOnly when the caller would write in someone else's territory without being an administrator. `terr` is territory.resolve()'s
    answer: own is True for the caller's own territory."""
    if terr.get("own"):
        return
    if ctx.get("is_admin") and ctx.get("type") != "api_key":
        return
    raise ViewOnly()
