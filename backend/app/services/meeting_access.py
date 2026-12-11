"""Who may see a meeting: admins see every meeting of the company, anyone else only the meetings in their own calendar."""
from __future__ import annotations

from typing import Any, Tuple

from fastapi import HTTPException, Request


def viewer(request: Request) -> Tuple[bool, str]:
    """(sees everything, the signed-in person's id). A caller with no person behind it, such as an internal job, sees everything."""
    auth: Any = getattr(request.state, "auth", None) or {}
    operator = str(auth.get("operator_id") or "")
    if not operator or auth.get("is_admin"):
        return True, operator
    return False, operator


def only_visible(stmt, request: Request):
    """Narrow a select(Meeting) to the meetings this person may see."""
    from app.models.models import Meeting

    sees_all, operator = viewer(request)
    return stmt if sees_all else stmt.where(Meeting.owner_id == operator)


def check(meeting, request: Request) -> None:
    """404 (not 403, so its existence is not revealed) when the meeting is not in this person's calendar."""
    sees_all, operator = viewer(request)
    if meeting is not None and not sees_all and (meeting.owner_id or "") != operator:
        raise HTTPException(status_code=404, detail="Meeting not found.")



def only_owner(request: Request) -> str:
    """The person to limit a meeting list to, or "" when this viewer sees every meeting."""
    sees_all, operator = viewer(request)
    return "" if sees_all else operator
