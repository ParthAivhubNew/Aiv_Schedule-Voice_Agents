from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from app.database import get_db
from app.models.models import Meeting, MeetingEventType, CalcomSetting
from app.services.calendar_service import calendar_service
from app.services import meeting_access as access
from app.services.org_settings import org_timezone, save_org

router = APIRouter(prefix="/calcom", tags=["Calcom Scheduler"])

class EventTypePayload(BaseModel):
    id: Optional[str] = None
    title: str
    slug: Optional[str] = None
    length: int = 15
    description: Optional[str] = ""
    locationType: Optional[str] = "google_meet"
    color: Optional[str] = "#10B981"
    isActive: Optional[bool] = True

class BookMeetingPayload(BaseModel):
    prospectName: str
    attendeeEmail: str
    date: str
    time: str
    hostEmail: Optional[str] = None
    eventTypeSlug: Optional[str] = "15-min-discovery"
    durationMinutes: Optional[int] = None
    notes: Optional[str] = ""
    missionName: Optional[str] = "Meeting"
    platform: Optional[str] = "Google Meet"
    format: Optional[str] = "video"

class CancelBookingPayload(BaseModel):
    reason: Optional[str] = "Cancelled by host/attendee"

class SettingsPayload(BaseModel):
    host_email: Optional[str] = None
    host_name: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    default_event_type_slug: Optional[str] = None
    default_duration: Optional[int] = None
    meeting_length: Optional[int] = None
    default_platform: Optional[str] = None
    timezone: Optional[str] = None
    working_hours_start: Optional[str] = None
    working_hours_end: Optional[str] = None
    working_days: Optional[List[str]] = None
    working_hours_by_day: Optional[Dict[str, Any]] = None
    slot_step_minutes: Optional[int] = None
    flex_minutes: Optional[int] = None
    lunch_start: Optional[str] = None
    lunch_end: Optional[str] = None
    buffer_before: Optional[int] = None
    buffer_after: Optional[int] = None
    auto_email_attendee: Optional[bool] = None
    auto_email_host: Optional[bool] = None
    prospect_timezone_override: Optional[str] = None
    booking_policy: Optional[Dict[str, Any]] = None
    invite_html_attendee: Optional[str] = None
    invite_html_host: Optional[str] = None


def _settings_public(st) -> Dict[str, Any]:
    from app.services.secret_box import mask_secret, open_secret
    from app.services.booking_policy import normalize_booking_policy
    plain = open_secret(st.api_key) if st.api_key else ""
    return {
        "host_email": st.host_email,
        "host_name": st.host_name,
        "api_key": mask_secret(plain) if plain else None,
        "has_api_key": bool(plain or st.api_key),
        "base_url": st.base_url,
        "default_event_type_slug": st.default_event_type_slug,
        "default_duration": st.default_duration,
        "default_platform": st.default_platform,
        "working_hours_start": st.working_hours_start,
        "working_hours_end": st.working_hours_end,
        "working_days": st.working_days,
        "working_hours_by_day": st.working_hours_by_day or {},
        "slot_step_minutes": st.slot_step_minutes or 15,
        "flex_minutes": st.flex_minutes or 0,
        "lunch_start": getattr(st, "lunch_start", None) or "12:00",
        "lunch_end": getattr(st, "lunch_end", None) or "13:00",
        "buffer_before": st.buffer_before,
        "buffer_after": st.buffer_after,
        "auto_email_attendee": st.auto_email_attendee,
        "auto_email_host": st.auto_email_host,
        "prospect_timezone_override": st.prospect_timezone_override or "",
        "booking_policy": normalize_booking_policy(getattr(st, "booking_policy", None)),
        "has_invite_html_attendee": bool((getattr(st, "invite_html_attendee", None) or "").strip()),
        "has_invite_html_host": bool((getattr(st, "invite_html_host", None) or "").strip()),
    }


@router.get("/overview")
async def get_overview(db: AsyncSession = Depends(get_db)):
    return await calendar_service.get_overview_stats(db)


@router.get("/event-types")
async def list_event_types(db: AsyncSession = Depends(get_db)):
    return await calendar_service.get_event_types(db)

@router.post("/event-types")
async def create_or_update_event_type(payload: EventTypePayload, db: AsyncSession = Depends(get_db)):
    return await calendar_service.create_or_update_event_type(db, payload.dict())

@router.delete("/event-types/{event_id}")
async def delete_event_type(event_id: str, db: AsyncSession = Depends(get_db)):
    success = await calendar_service.delete_event_type(db, event_id)
    return {"success": success, "deletedId": event_id}

@router.get("/slots")
async def get_slots(
    date: str = Query(..., description="YYYY-MM-DD"),
    event_type_slug: str = Query("15-min-discovery"),
    db: AsyncSession = Depends(get_db)
):
    slots = await calendar_service.get_available_slots(db, date_str=date, event_type_slug=event_type_slug)
    return {"date": date, "eventTypeSlug": event_type_slug, "slots": slots}

@router.get("/check")
async def check_time(
    date: str = Query(..., description="YYYY-MM-DD"),
    time: str = Query(..., description="HH:MM"),
    event_type_slug: str = Query("15-min-discovery"),
    db: AsyncSession = Depends(get_db),
):
    return await calendar_service.explain_time(db, date, time, event_type_slug, named=True)


@router.get("/day")
async def day_view(
    date: str = Query(..., description="YYYY-MM-DD"),
    event_type_slug: str = Query("15-min-discovery"),
    db: AsyncSession = Depends(get_db),
):
    """Every start time of one day with a yes or a reason, so a closed day or a taken time is never unexplained."""
    slots = await calendar_service.get_available_slots(db, date_str=date, event_type_slug=event_type_slug)
    if slots:
        return {"date": date, "open": True, "reason": "", "slots": [{"time": s["time"], "available": bool(s.get("available")), "reason": "" if s.get("available") else s.get("reason") or "Not free"} for s in slots]}
    why = await calendar_service.explain_time(db, date, "12:00", event_type_slug, named=True)
    return {"date": date, "open": False, "reason": why["reason"], "fix": why["fix"], "slots": [], "nextDay": why["nextDay"]}


async def _own_booking(db: AsyncSession, booking_id: str, request: Request) -> None:
    """Stops one person reaching into another's meeting (cancel, move, calendar file) by its id."""
    found = (await db.execute(select(Meeting).where((Meeting.id == booking_id) | (Meeting.calcom_booking_id == booking_id)))).scalars().first()
    access.check(found, request)


@router.get("/bookings")
async def list_bookings(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(access.only_visible(select(Meeting), request).order_by(Meeting.created_at.desc()))
    meetings = result.scalars().all()
    return [{
        "id": m.id,
        "prospect": m.prospect,
        "attendeeEmail": m.attendee_email or "",
        "host": m.host,
        "hostEmail": m.host_email or "",
        "mission": m.mission,
        "date": m.date,
        "time": m.time,
        "hostTimezone": m.host_timezone or "Europe/London",
        "prospectTimezone": m.prospect_timezone or m.host_timezone or "Europe/London",
        "prospectDate": m.prospect_date or m.date,
        "prospectTime": m.prospect_time or m.time,
        "duration": m.duration,
        "status": m.status,
        "fit": m.fit,
        "channel": m.channel,
        "format": m.format,
        "platform": m.platform,
        "videoLink": m.video_link,
        "dialIn": m.dial_in,
        "calcomBookingId": m.calcom_booking_id,
        "eventTypeSlug": m.event_type_slug,
        "ownerId": m.owner_id or "",
        "prep": m.prep,
        "cancellationReason": m.cancellation_reason,
        "createdAt": m.created_at.isoformat() if m.created_at else None
    } for m in meetings]

@router.post("/book")
async def book_meeting(payload: BookMeetingPayload, db: AsyncSession = Depends(get_db)):
    if not payload.prospectName or not payload.attendeeEmail:
        raise HTTPException(status_code=400, detail="prospectName and attendeeEmail are required")
    if not payload.date or not payload.time:
        raise HTTPException(status_code=400, detail="date and time are required")
        
    res = await calendar_service.create_booking(
        db=db,
        prospect_name=payload.prospectName,
        attendee_email=payload.attendeeEmail,
        date_str=payload.date,
        time_str=payload.time,
        host_email=payload.hostEmail,
        event_type_slug=payload.eventTypeSlug or "15-min-discovery",
        duration_minutes=payload.durationMinutes,
        notes=payload.notes or "",
        mission_name=payload.missionName or "Meeting",
        format_type=payload.format or "video",
        platform=payload.platform or "Google Meet"
    )
    return res

@router.post("/bookings/{booking_id}/cancel")
async def cancel_booking(booking_id: str, payload: CancelBookingPayload, request: Request, db: AsyncSession = Depends(get_db)):
    await _own_booking(db, booking_id, request)
    res = await calendar_service.cancel_booking(db, booking_id, reason=payload.reason or "User requested cancellation")
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Booking not found"))
    return res

@router.get("/settings")
async def get_settings(db: AsyncSession = Depends(get_db)):
    st = await calendar_service.get_or_create_settings(db)
    return {**_settings_public(st), "timezone": await org_timezone(db), "meeting_length": await calendar_service.meeting_length(db, st)}

@router.post("/settings")
async def update_settings(payload: SettingsPayload, db: AsyncSession = Depends(get_db)):
    data = payload.dict(exclude_unset=True)
    if data.get("meeting_length") is not None and data["meeting_length"] not in (15, 30, 45, 60):
        raise HTTPException(status_code=400, detail="A meeting can be 15, 30, 45 or 60 minutes long.")
    # The calendar shows the organisation timezone; editing it here edits it everywhere.
    if data.get("timezone"):
        try:
            await save_org(db, {"timezone": data.pop("timezone")})
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
    st = await calendar_service.save_settings(db, data)
    response: Dict[str, Any] = {
        "success": True,
        "settings": {**_settings_public(st), "timezone": await org_timezone(db)},
    }
    # A freshly saved key on a blank Cal.com account should just start working:
    # auto-sync links/provisions the meeting types so bookings can go to Cal.com.
    if getattr(st, "api_key", None):
        try:
            response["sync"] = await calendar_service.sync_calcom_event_types(db, auto_create=True)
        except Exception as sync_err:
            response["sync"] = {"success": False, "error": str(sync_err)[:200]}
    return response


@router.post("/sync-event-types")
async def sync_event_types(auto_create: bool = True, db: AsyncSession = Depends(get_db)):
    """Reconcile local meeting types with the connected Cal.com account (cloud v2)."""
    return await calendar_service.sync_calcom_event_types(db, auto_create=auto_create)

@router.post("/test-connection")
async def test_calcom_connection(db: AsyncSession = Depends(get_db)):
    return await calendar_service.check_calcom_status(db)


from fastapi.responses import Response

class RescheduleBookingPayload(BaseModel):
    date: str
    time: str
    reason: Optional[str] = ""

@router.post("/bookings/{booking_id}/reschedule")
async def reschedule_booking(booking_id: str, payload: RescheduleBookingPayload, request: Request, db: AsyncSession = Depends(get_db)):
    await _own_booking(db, booking_id, request)
    res = await calendar_service.reschedule_booking(db, booking_id, new_date=payload.date, new_time=payload.time, reason=payload.reason or "")
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error", "Booking not found"))
    return res

@router.get("/bookings/{booking_id}/ics")
async def download_booking_ics(booking_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Meeting).where(Meeting.id == booking_id))
    meeting = result.scalars().first()
    if not meeting:
        res2 = await db.execute(select(Meeting).where(Meeting.calcom_booking_id == booking_id))
        meeting = res2.scalars().first()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    access.check(meeting, request)

    ics_text = calendar_service.generate_ics(meeting)
    return Response(
        content=ics_text,
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="meeting-{meeting.id}.ics"'}
    )


class CommunicationAccountPayload(BaseModel):
    id: Optional[str] = None
    provider: str = "google"  # google, outlook, smtp, zoom
    name: Optional[str] = None
    status: Optional[str] = "connected"
    email: Optional[str] = None
    senderName: Optional[str] = None
    apiKey: Optional[str] = None
    password: Optional[str] = None
    config: Optional[Dict[str, Any]] = None

@router.get("/accounts")
async def list_communication_accounts(db: AsyncSession = Depends(get_db)):
    return await calendar_service.get_communication_accounts(db)

@router.post("/accounts")
async def save_communication_account(payload: CommunicationAccountPayload, db: AsyncSession = Depends(get_db)):
    data = payload.dict()
    cfg = data.get("config") or {}
    if payload.email:
        cfg["email"] = payload.email
    if payload.senderName:
        cfg["sender_name"] = payload.senderName
    cfg["provider"] = payload.provider
    data["config"] = cfg
    return await calendar_service.save_communication_account(db, data)

@router.delete("/accounts/{account_id}")
async def delete_communication_account(account_id: str, db: AsyncSession = Depends(get_db)):
    success = await calendar_service.delete_communication_account(db, account_id)
    return {"success": success, "accountId": account_id}

@router.get("/invite-preview")
async def invite_preview(
    role: str = Query("attendee"),
    prospect_name: Optional[str] = Query(None),
    date: Optional[str] = Query(None),
    time: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Live HTML preview of the meeting invite email (uses company profile + settings)."""
    return await calendar_service.preview_booking_invite(
        db,
        role=role,
        prospect_name=prospect_name,
        when_iso_date=date,
        when_time=time,
    )


class InviteTemplatePayload(BaseModel):
    role: Optional[str] = "attendee"  # attendee | host | both
    html: Optional[str] = None
    clear: Optional[bool] = False


@router.post("/invite-template")
async def save_invite_template(payload: InviteTemplatePayload, db: AsyncSession = Depends(get_db)):
    return await calendar_service.save_invite_template(
        db,
        role=payload.role or "attendee",
        html=payload.html,
        clear=bool(payload.clear),
    )


@router.post("/accounts/{account_id}/test")
async def test_communication_account(account_id: str, db: AsyncSession = Depends(get_db)):
    return await calendar_service.test_communication_account(db, account_id)
