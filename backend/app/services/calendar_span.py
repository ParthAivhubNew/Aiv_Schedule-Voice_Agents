"""Every app's items between two dates for "Meetings & availability": agenda.day()'s rules, one query per kind."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import Date, cast, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.models import (CallLog, EmailCampaign, EmailEnrollment, EmailMessage, JourneyTask, LeadAccount, Meeting, Operator,
                               ScheduleItem, SocialPost)
from app.services.agenda import FORMAT, MEETING_STATUS, POST_STATUS, _local_hhmm, _post_title, window

MAX_DAYS = 100
TASK_LIMIT = 300
OLD_PAGE_NAME = "Meeting Scheduler"
CANCELLED = ("cancelled", "canceled")
NOT_BLOCKING = CANCELLED + ("not_fit",)


def minutes_of(text: Optional[str]) -> int:
    found = re.search(r"\d+", text or "")
    n = int(found.group()) if found else 0
    if n and "hour" in (text or "").lower():
        n *= 60
    return n or 15


def how_booked(m: Meeting) -> str:
    if m.call_id:
        return "ai_call"
    if m.source_post_id:
        return "social_post"
    if re.search(r"lead gen", m.mission or "", re.I):
        return "by_hand"
    return "booking_link" if m.channel == "calendar" else "calendar"


def _item(app: str, kind: str, id_: str, day: str, title: str, **more: Any) -> Dict[str, Any]:
    return {"app": app, "kind": kind, "id": id_, "date": day, "time": "", "minutes": 0, "title": title, "detail": "", "status": "", "owner_id": "", "owner": "",
            "lead_id": "", "lead_ids": [], "href": "", **more}


def _local_day(column, tz: str):
    return cast(func.timezone(tz, func.timezone("UTC", column)), Date)


async def span(db: AsyncSession, first: str, last: str, entitled: Dict[str, Any], tz: str, only_owner: str = "", me: str = "") -> Dict[str, Any]:
    from app.services.calendar_service import _date_aliases, _norm_time, calendar_service
    from app.services.timezone_service import now_in, tzinfo

    zone = str(tzinfo(tz))
    start, end = window(first, tz)[0], window(last, tz)[1]
    now = now_in(tz)
    today = now.strftime("%Y-%m-%d")
    day0, day1 = date.fromisoformat(first), date.fromisoformat(last)
    days = [day0 + timedelta(days=i) for i in range((day1 - day0).days + 1)]
    as_iso = {alias: d.isoformat() for d in days for alias in _date_aliases(datetime(d.year, d.month, d.day))}

    voice, leads, social = (bool(entitled.get(k)) for k in ("voice", "leads", "social"))
    items: List[Dict[str, Any]] = []
    busy: List[Dict[str, Any]] = []
    owner_ids: Set[str] = set()

    all_meetings = (await db.execute(select(Meeting).where(Meeting.date.in_(list(as_iso))))).scalars().all()
    live = [m for m in all_meetings if (m.status or "").lower() not in CANCELLED]
    mine = [m for m in live if not only_owner or m.owner_id == only_owner]
    companies = {m.lead_id for m in mine if m.lead_id}
    names = dict((await db.execute(select(LeadAccount.id, LeadAccount.name).where(LeadAccount.id.in_(list(companies))))).all()) if companies else {}
    summaries: Dict[str, str] = {}
    if any(m.call_id for m in mine):
        from app.services.call_log_writer import log_id_for_call

        logs = {log_id_for_call(m.call_id): m.id for m in mine if m.call_id}
        for lid, text in (await db.execute(select(CallLog.id, CallLog.summary).where(CallLog.id.in_(list(logs))))).all():
            summaries[logs[lid]] = text or ""
    if voice or leads:
        for m in mine:
            day, time, status = as_iso[m.date], _norm_time(m.time), (m.status or "upcoming").lower()
            length = minutes_of(m.duration)
            over = datetime.fromisoformat(f"{day}T{time}") + timedelta(minutes=length) <= now.replace(tzinfo=None)
            owner_ids.add(m.owner_id or "")
            items.append(_item("meeting", "meeting", m.id, day, m.prospect or m.attendee or "Meeting", time=time, minutes=length,
                               detail=names.get(m.lead_id or "", "") or ("" if m.mission == OLD_PAGE_NAME else m.mission or ""), status=MEETING_STATUS.get(status, status.replace("_", " ").capitalize()),
                               owner_id=m.owner_id or "", lead_id=m.lead_id or "", how=how_booked(m), where=FORMAT.get(m.format or "video", "Meeting"),
                               platform=(m.platform or "") if (m.format or "video") == "video" else "", join=m.video_link or "", summary=summaries.get(m.id, ""),
                               blocks=status not in NOT_BLOCKING,
                               needs_result=over and status in ("upcoming", "needs_outcome") and not (m.outcome or "").strip()))
    # A meeting nobody owns also takes this person's time, though only admins may see whose it is
    if only_owner:
        busy = [{"date": as_iso[m.date], "time": _norm_time(m.time), "minutes": minutes_of(m.duration)}
                for m in live if not m.owner_id and (m.status or "").lower() not in NOT_BLOCKING]

    if voice:
        known = {m.id for m in all_meetings}
        for s in (await db.execute(select(ScheduleItem).where(ScheduleItem.day.in_([d.isoformat() for d in days])))).scalars().all():
            if s.meeting_id and s.meeting_id in known:
                continue
            items.append(_item("voice", "scheduled_call", s.id, s.day, s.prospect or "Call", time=_norm_time(s.time) if s.time else "", minutes=10, detail=s.mission or "",
                               status="Done" if s.status == "completed" else "Queued", done=s.status == "completed", href="#/voice/schedule"))
    if voice or leads:
        for a in (await db.execute(select(LeadAccount).where(LeadAccount.next_action_at >= start, LeadAccount.next_action_at < end))).scalars().all():
            if (a.stage or "") in ("do_not_contact", "lost"):
                continue
            when = a.next_action_at.replace(tzinfo=timezone.utc).astimezone(tzinfo(tz))
            owner_ids.add(a.owner_id or "")
            items.append(_item("voice" if voice else "leads", "callback", a.id, when.strftime("%Y-%m-%d"), a.name or "", time=when.strftime("%H:%M"), minutes=15,
                               detail=a.next_action or "Follow up", owner_id=a.owner_id or "", lead_id=a.id, late=when < now,
                               href="#/voice/list" if voice else f"#/leadgen/lead/{a.id}"))
    if social:
        items += await _posts(db, start, end, tz)
    if leads:
        items += await _campaigns(db, first, last, start, end, zone, tz, companies, today)

    owner_ids.discard("")
    people = dict((await db.execute(select(Operator.id, Operator.name).where(Operator.id.in_(list(owner_ids))))).all()) if owner_ids else {}
    for i in items:
        i["owner"] = people.get(i["owner_id"], "") if i["owner_id"] else ""
    items.sort(key=lambda i: (i["date"], i["time"] == "", i["time"], i["title"]))

    setting = await calendar_service.get_or_create_settings(db)
    length = await calendar_service.meeting_length(db, setting)
    step = int(getattr(setting, "slot_step_minutes", 0) or 0)
    return {"start": first, "end": last, "timezone": tz, "today": today, "apps": [k for k in ("voice", "leads", "social") if entitled.get(k)],
            "me": me, "items": items, "busy": busy, "length": length, "step": step if step in (15, 30, 45, 60) else (30 if length >= 30 else 15)}


async def _posts(db: AsyncSession, start: datetime, end: datetime, tz: str) -> List[Dict[str, Any]]:
    from app.api.scheduler_insights import is_test
    from app.services.timezone_service import tzinfo

    lo, hi = (x.replace(tzinfo=timezone.utc).timestamp() * 1000 for x in (start, end))
    out = []
    for p in (await db.execute(select(SocialPost).where(SocialPost.due_at_ms >= lo, SocialPost.due_at_ms < hi))).scalars().all():
        if is_test(p):
            continue
        when = datetime.fromtimestamp(p.due_at_ms / 1000, tz=timezone.utc).astimezone(tzinfo(tz))
        status = p.status or "draft"
        out.append(_item("social", "post", p.id, when.strftime("%Y-%m-%d"), _post_title(p), time=when.strftime("%H:%M"), status=POST_STATUS.get(status, status),
                         done=status == "published", failed=status == "failed", waiting=status in ("awaiting_approval", "needs_approval"), href="#/scheduler/plan"))
    return out


async def _campaigns(db: AsyncSession, first: str, last: str, start: datetime, end: datetime, zone: str, tz: str, companies: Set[str], today: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    names = dict((await db.execute(select(EmailCampaign.id, EmailCampaign.name))).all())
    due = (EmailEnrollment.status == "active", EmailEnrollment.next_action_at >= start, EmailEnrollment.next_action_at < end)
    day_due = _local_day(EmailEnrollment.next_action_at, zone)
    meeting_too: Dict[tuple, List[str]] = {}
    if companies:
        for cid, day, lead in (await db.execute(select(EmailEnrollment.campaign_id, day_due, EmailEnrollment.lead_id).where(
                *due, EmailEnrollment.lead_id.in_(list(companies))).distinct())).all():
            meeting_too.setdefault((cid, day), []).append(lead)
    grouped = select(EmailEnrollment.campaign_id.label("cid"), day_due.label("day"), EmailEnrollment.next_action_at.label("at")).where(*due).subquery()
    for cid, day, n, at in (await db.execute(select(grouped.c.cid, grouped.c.day, func.count(), func.min(grouped.c.at)).group_by(grouped.c.cid, grouped.c.day))).all():
        out.append(_item("leads", "campaign_emails", cid, day.isoformat(), f"{n} email{'s' if n != 1 else ''} due", time=_local_hhmm(at, tz),
                         detail=names.get(cid, "") or "A campaign", lead_ids=sorted(meeting_too.get((cid, day), [])), href="#/leadgen/outreach"))

    today_start = window(today, tz)[0]
    late_too = first <= today <= last
    where = [JourneyTask.status == "open", JourneyTask.due_at < end] + ([] if late_too else [JourneyTask.due_at >= start])
    for t in (await db.execute(select(JourneyTask).where(*where).order_by(JourneyTask.due_at).limit(TASK_LIMIT))).scalars().all():
        late = t.due_at < today_start
        if late and not late_too:
            continue
        day = today if late else t.due_at.replace(tzinfo=timezone.utc).astimezone(_zone(tz)).strftime("%Y-%m-%d")
        out.append(_item("leads", "journey_task", t.id, day, t.title or "Task", time="" if late else _local_hhmm(t.due_at, tz), late=late,
                         detail=" · ".join(x for x in (t.contact or t.company, names.get(t.campaign_id, "")) if x), status="Overdue" if late else "To do",
                         lead_id=t.lead_id or "", href="#/leadgen/outreach"))

    for column, kind, one, many, href in ((EmailMessage.sent_at, "emails_sent", "campaign email sent", "campaign emails sent", "#/leadgen/outreach"),
                                          (EmailMessage.replied_at, "replies", "reply to your campaigns", "replies to your campaigns", "#/leadgen/mail")):
        inner = select(_local_day(column, zone).label("day")).where(EmailMessage.is_warmup.is_(False), column >= start, column < end).subquery()
        for day, n in (await db.execute(select(inner.c.day, func.count()).group_by(inner.c.day))).all():
            out.append(_item("leads", kind, f"{kind}_{day.isoformat()}", day.isoformat(), f"{n} {one if n == 1 else many}", done=kind == "emails_sent", href=href))
    return out


def _zone(tz: str):
    from app.services.timezone_service import tzinfo

    return tzinfo(tz)
