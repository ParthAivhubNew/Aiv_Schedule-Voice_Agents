"""Journeys: the screen's API. Every route is a thin wrapper over app.services.journeys, the same functions the AI chat uses.

GET    /journeys                      every journey, with its numbers
GET    /journeys/templates            the ready-made journeys
POST   /journeys                      a new draft (name, goal, steps)
POST   /journeys/from-template        a draft from a ready-made journey
POST   /journeys/draft                a draft written by the AI from the business profile and a goal
GET    /journeys/tasks                manual steps waiting for a person (status, journey, due today)
POST   /journeys/tasks/{id}/done|skip
GET    /journeys/approvals            emails waiting to be approved (journey=)
PATCH  /journeys/approvals/{id}       change the subject or text before it goes
POST   /journeys/approvals/{id}/approve, POST /journeys/approvals/approve-all
GET    /journeys/{id}                 one journey: steps, settings, the check before starting, tasks, people
PUT    /journeys/{id}/steps           replace the steps (people keep their place)
PATCH  /journeys/{id}/settings        name, goal, sending days and hours, mailboxes, daily cap, exit rules
POST   /journeys/{id}/status          running | paused | stopped | archived | unarchived
POST   /journeys/{id}/people          add people (a list, or people given); dry_run only counts
GET    /journeys/{id}/suggestions     plain advice from the journey's own numbers
POST   /journeys/{id}/clone, DELETE /journeys/{id}
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.auth_middleware import current
from app.database import get_db
from app.models.models import EmailApproval, EmailCampaign, EmailEnrollment, EmailMessage, EmailSequenceStep, JourneyTask
from app.services import journeys as J

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/journeys", tags=["Email campaigns"])


async def _journey(db: AsyncSession, journey_id: str) -> EmailCampaign:
    camp = (await db.execute(select(EmailCampaign).where(EmailCampaign.id == journey_id))).scalars().first()
    if not camp:
        raise HTTPException(status_code=404, detail="That email campaign isn't there any more.")
    return camp


def _fail(err: J.JourneyError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(err))


class JourneyIn(BaseModel):
    name: str
    goal: str = ""
    steps: List[Dict[str, Any]] = []
    mailbox_ids: Optional[List[str]] = None
    settings: Dict[str, Any] = {}


class TemplateIn(BaseModel):
    key: str
    name: str = ""


class DraftIn(BaseModel):
    goal: str
    audience: str = ""
    channels: List[str] = []
    count: int = 3
    name: str = ""


class StepsIn(BaseModel):
    steps: List[Dict[str, Any]]


class StatusIn(BaseModel):
    status: str


class PeopleIn(BaseModel):
    list_id: str = ""
    how_many: int = 200
    people: List[Dict[str, Any]] = []
    dry_run: bool = False


class TaskIn(BaseModel):
    outcome: str = ""


@router.get("")
async def list_all(request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    return {"journeys": await J.list_journeys(db, ctx["org_id"])}


@router.get("/templates")
async def ready_made(request: Request):
    current(request)
    return {"templates": J.templates()}


@router.post("")
async def create(body: JourneyIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        camp = await J.create(db, name=body.name, goal=body.goal, steps=body.steps, mailbox_ids=body.mailbox_ids, settings=body.settings, owner_id=ctx.get("operator_id") or "")
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}


@router.post("/from-template")
async def from_template(body: TemplateIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        camp = await J.from_template(db, body.key, name=body.name, owner_id=ctx.get("operator_id") or "")
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}


@router.post("/draft")
async def draft(body: DraftIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        camp = await J.ai_draft(db, ctx, goal=body.goal, audience=body.audience, channels=body.channels, count=body.count, name=body.name,
                                owner_id=ctx.get("operator_id") or "")
    except J.JourneyError as err:
        raise _fail(err)
    except HTTPException:
        raise  # already says what is wrong, such as today's writing limit
    except Exception as err:
        logger.exception("[journeys] the AI draft failed")
        raise HTTPException(status_code=503, detail="The writer isn't available just now, so nothing was written. Try again in a minute, or pick a ready-made email campaign.") from err
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}


@router.get("/tasks")
async def tasks(request: Request, status: str = "open", journey: str = "", today: bool = False, db: AsyncSession = Depends(get_db)):
    current(request)
    due = None
    if today:  # the end of the company's day, not UTC's
        from app.services.org_settings import org_timezone

        due = J.day_bounds_utc(await org_timezone(db))[1]
    if status == "open":
        await J.close_resolved_tasks(db, journey)
        await db.commit()
    return {"tasks": await J.list_tasks(db, status=status, campaign_id=journey, due_before=due)}


@router.post("/tasks/{task_id}/done")
async def task_done(task_id: str, body: TaskIn, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    try:
        out = await J.complete_task(db, task_id, "done", body.outcome)
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"task": out}


class TaskDraftIn(BaseModel):
    page: Optional[Dict[str, str]] = None


@router.post("/tasks/{task_id}/draft")
async def task_draft(task_id: str, body: TaskDraftIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        out = await J.draft_linkedin(db, ctx, task_id, body.page)
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return out


@router.post("/tasks/{task_id}/skip")
async def task_skip(task_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    try:
        out = await J.complete_task(db, task_id, "skipped")
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"task": out}


class ApprovalEdit(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


class ApproveAllIn(BaseModel):
    journey: str = ""


@router.get("/approvals")
async def approvals(request: Request, journey: str = "", db: AsyncSession = Depends(get_db)):
    current(request)
    rows = await J.list_approvals(db, journey)
    return {"approvals": rows, "count": len(rows)}


@router.patch("/approvals/{approval_id}")
async def approval_edit(approval_id: str, body: ApprovalEdit, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    try:
        out = await J.edit_approval(db, approval_id, subject=body.subject, body=body.body)
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"approval": out}


@router.post("/approvals/approve-all")
async def approval_all(body: ApproveAllIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        n = await J.approve_all(db, body.journey, by=ctx.get("operator_id") or "")
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"approved": n}


@router.post("/approvals/{approval_id}/approve")
async def approval_ok(approval_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    try:
        n = await J.approve(db, [approval_id], by=ctx.get("operator_id") or "")
    except J.JourneyError as err:
        raise _fail(err)
    if not n:
        raise HTTPException(status_code=400, detail="That email isn't waiting any more.")
    await db.commit()
    return {"approved": n}


@router.get("/{journey_id}/preview")
async def preview(journey_id: str, request: Request, enrollment_id: str = "", step_key: str = "", db: AsyncSession = Depends(get_db)):
    """One email as a real person in this journey would get it, with the footer. Nothing is sent or saved."""
    current(request)
    try:
        return await J.preview(db, await _journey(db, journey_id), enrollment_id, step_key)
    except J.JourneyError as err:
        raise _fail(err)


@router.get("/{journey_id}/results")
async def journey_results(journey_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    return await J.results(db, await _journey(db, journey_id))


@router.get("/{journey_id}")
async def one(journey_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    return {"journey": await J.summary(db, await _journey(db, journey_id), ctx["org_id"])}


@router.put("/{journey_id}/steps")
async def put_steps(journey_id: str, body: StepsIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    camp = await _journey(db, journey_id)
    try:
        await J.save_steps(db, camp, J.clean_steps(body.steps))
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}


@router.patch("/{journey_id}/settings")
async def patch_settings(journey_id: str, body: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    camp = await _journey(db, journey_id)
    try:
        await J.update_settings(db, camp, body)
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}


@router.post("/{journey_id}/status")
async def status(journey_id: str, body: StatusIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    camp = await _journey(db, journey_id)
    try:
        await J.set_status(db, camp, body.status, ctx["org_id"])
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}


@router.post("/{journey_id}/people")
async def add_people(journey_id: str, body: PeopleIn, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    camp = await _journey(db, journey_id)
    try:
        people = body.people or (await J.people_from_list(db, body.list_id, body.how_many) if body.list_id else [])
        if not people:
            raise J.JourneyError("Choose a list, or give the people to add.")
        out = await J.enrol(db, camp, people, ctx["org_id"], dry_run=body.dry_run)
    except J.JourneyError as err:
        raise _fail(err)
    if not body.dry_run:
        await db.commit()
    return {**out, "dry_run": body.dry_run}


@router.delete("/{journey_id}/people/{enrollment_id}")
async def remove_person(journey_id: str, enrollment_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    row = (await db.execute(select(EmailEnrollment).where(EmailEnrollment.id == enrollment_id, EmailEnrollment.campaign_id == journey_id))).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="That person isn't in this email campaign.")
    contacted = (await db.execute(select(EmailMessage.id).where(
        EmailMessage.enrollment_id == row.id, EmailMessage.status.in_(("sent", "delivered", "replied", "bounced"))).limit(1))).first()
    if contacted:  # kept, ended: deleting it would erase the record that they were already emailed, and they could be added and emailed again
        await J.exit_enrollment(db, row, "removed", status="finished")
        await db.commit()
        return {"ok": True, "kept": True}
    await J.cancel_tasks(db, row.id)
    await J.cancel_approvals(db, row.id)
    await J.cancel_queued_calls(db, row)
    await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.get("/{journey_id}/suggestions")
async def suggestions(journey_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    camp = await _journey(db, journey_id)
    steps = [J.step_out(s) for s in await J.steps_of(db, camp.id)]
    return {"suggestions": J.suggestions_from(await J.results(db, camp), steps)}


@router.post("/{journey_id}/clone")
async def clone(journey_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    ctx = current(request)
    copy = await J.clone(db, await _journey(db, journey_id))
    await db.commit()
    return {"journey": await J.summary(db, copy, ctx["org_id"])}


@router.delete("/{journey_id}")
async def delete(journey_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    current(request)
    camp = await _journey(db, journey_id)
    for enr in (await db.execute(select(EmailEnrollment).where(EmailEnrollment.campaign_id == camp.id))).scalars().all():
        await J.cancel_queued_calls(db, enr)  # a call already lined up for someone in this journey must not go out after it is gone
    for model in (EmailEnrollment, EmailSequenceStep, JourneyTask, EmailApproval):
        for row in (await db.execute(select(model).where(model.campaign_id == camp.id))).scalars().all():
            await db.delete(row)
    await db.delete(camp)
    await db.commit()
    return {"ok": True}


class ChangesIn(BaseModel):
    changes: List[Dict[str, Any]]


@router.post("/{journey_id}/changes")
async def apply_changes(journey_id: str, body: ChangesIn, request: Request, db: AsyncSession = Depends(get_db)):
    """The same changes the chat offers (add, remove or change a step, a wait, a setting), applied when the person confirms them on screen."""
    ctx = current(request)
    camp = await _journey(db, journey_id)
    try:
        await J.apply_changes(db, camp, body.changes)
    except J.JourneyError as err:
        raise _fail(err)
    await db.commit()
    return {"journey": await J.summary(db, camp, ctx["org_id"])}
