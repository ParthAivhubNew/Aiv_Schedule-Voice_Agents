from fastapi import APIRouter, Depends, File, Form, HTTPException, BackgroundTasks, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import delete
from app.database import get_db, AsyncSessionLocal
from app.models.models import CompanyProfile, KnowledgeSource, KnowledgeChunk, Service, FAQ, Notification, Connection
from app.schemas.schemas import CompanyProfileSchema, KnowledgeSourceSchema, ServiceSchema, FAQSchema, NotificationSchema
from app.services.secret_box import open_config, seal_config
from app.services.crawler_service import crawl_and_index_source_task
from app.services.rag_service import search_knowledge
from app.services.org_settings import load_org, org_dict, save_org
from typing import Dict, Any, List
import uuid

router = APIRouter(prefix="/profile", tags=["Profile & Knowledge"])


@router.get("", response_model=dict)
async def get_profile(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(CompanyProfile).where(CompanyProfile.id == "default"))
    profile = result.scalars().first()
    if not profile:
        profile = CompanyProfile(id="default")
        db.add(profile)
        await db.commit()
        await db.refresh(profile)
        
    return {
        "name": profile.name,
        "spokenName": getattr(profile, "spoken_name", None) or "",
        "pitch": profile.pitch,
        "industry": profile.industry,
        "website": profile.website,
        "social": profile.social,
        "callerName": profile.caller_name,
        "callerId": profile.caller_id,
        "tone": profile.tone,
        "disclosure": profile.disclosure,
        "legalName": profile.legal_name,
        "icoRef": profile.ico_ref,
        "dpoContact": profile.dpo_contact,
        "postalAddress": getattr(profile, "postal_address", "") or "",
        "dncNotes": profile.dnc_notes,
        **org_dict(profile),
        "lunchStart": profile.lunch_start,
        "lunchEnd": profile.lunch_end,
        "callHoursPolicy": profile.call_hours_policy,
        "weekdayStart": profile.weekday_start,
        "weekdayEnd": profile.weekday_end,
        "callOpener": getattr(profile, "call_opener", None) or "",
        "callHook": getattr(profile, "call_hook", None) or "",
        "closingAsk": getattr(profile, "closing_ask", None) or "",
        "customRules": getattr(profile, "custom_rules", None) or "",
        "demoScript": getattr(profile, "demo_script", None) or "",
    }

@router.get("/org")
async def get_org_settings(db: AsyncSession = Depends(get_db)):
    """Organisation time settings every screen formats dates with."""
    return await load_org(db)


@router.put("/org")
async def update_org_settings(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    try:
        org = await save_org(db, payload)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    await db.commit()
    return org


@router.put("", response_model=dict)
async def update_profile(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(CompanyProfile).where(CompanyProfile.id == "default"))
    profile = result.scalars().first()
    if not profile:
        profile = CompanyProfile(id="default")
        db.add(profile)
        
    if "name" in payload:
        from app.services.telnyx_provisioning import company_name_problem

        if str(payload["name"] or "").strip() != (profile.name or "").strip() and company_name_problem(payload["name"]):
            raise HTTPException(status_code=422, detail=company_name_problem(payload["name"]))
        profile.name = payload["name"]
    if "spokenName" in payload or "spoken_name" in payload:
        raw = payload.get("spokenName") if "spokenName" in payload else payload.get("spoken_name")
        profile.spoken_name = (str(raw).strip() if raw is not None else "") or None
    if "pitch" in payload: profile.pitch = payload["pitch"]
    if "industry" in payload: profile.industry = payload["industry"]
    if "website" in payload: profile.website = payload["website"]
    if "social" in payload: profile.social = payload["social"]
    if "callerName" in payload or "caller_name" in payload:
        profile.caller_name = payload.get("callerName") or payload.get("caller_name", profile.caller_name)
    if "callerId" in payload or "caller_id" in payload:
        raw_cid = payload.get("callerId") if "callerId" in payload else payload.get("caller_id")
        clean_cid = str(raw_cid).strip() if raw_cid is not None else ""
        if clean_cid:
            from app.api.calls import normalize_phone_number
            clean_cid = normalize_phone_number(clean_cid)
        profile.caller_id = clean_cid or None
        if clean_cid:
            tele_res = await db.execute(select(Connection).where(Connection.group_name.in_(["Telephony", "Voice Orchestration"])))
            for c in tele_res.scalars().all():
                if c.config and isinstance(c.config, dict):
                    cfg = open_config(c.config)
                    cfg["phoneNumber"] = clean_cid
                    c.config = seal_config(cfg)
    if "tone" in payload: profile.tone = payload["tone"]
    if "disclosure" in payload: profile.disclosure = payload["disclosure"]
    if "legalName" in payload or "legal_name" in payload:
        profile.legal_name = payload.get("legalName") or payload.get("legal_name", profile.legal_name)
    if "icoRef" in payload or "ico_ref" in payload:
        profile.ico_ref = payload.get("icoRef") or payload.get("ico_ref", profile.ico_ref)
    if "dpoContact" in payload or "dpo_contact" in payload:
        profile.dpo_contact = payload.get("dpoContact") or payload.get("dpo_contact", profile.dpo_contact)
    if "postalAddress" in payload or "postal_address" in payload:
        profile.postal_address = str(payload.get("postalAddress", payload.get("postal_address", "")) or "").strip()[:400]
    if "dncNotes" in payload or "dnc_notes" in payload:
        profile.dnc_notes = payload.get("dncNotes") or payload.get("dnc_notes", profile.dnc_notes)
    org_patch = {k: payload[k] for k in ("timezone", "weekStart", "week_start", "timeFormat", "time_format", "approverEmails", "approver_emails") if k in payload}
    if org_patch.get("timezone") == "":
        org_patch.pop("timezone")
    if org_patch:
        try:
            await save_org(db, org_patch)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
    if "lunchStart" in payload or "lunch_start" in payload:
        profile.lunch_start = payload.get("lunchStart") or payload.get("lunch_start", profile.lunch_start)
    if "lunchEnd" in payload or "lunch_end" in payload:
        profile.lunch_end = payload.get("lunchEnd") or payload.get("lunch_end", profile.lunch_end)
    if "callHoursPolicy" in payload or "call_hours_policy" in payload:
        profile.call_hours_policy = payload.get("callHoursPolicy") or payload.get("call_hours_policy", profile.call_hours_policy)
    if "weekdayStart" in payload or "weekday_start" in payload:
        profile.weekday_start = payload.get("weekdayStart") or payload.get("weekday_start", profile.weekday_start)
    if "weekdayEnd" in payload or "weekday_end" in payload:
        profile.weekday_end = payload.get("weekdayEnd") or payload.get("weekday_end", profile.weekday_end)
    if "callOpener" in payload or "call_opener" in payload:
        profile.call_opener = payload.get("callOpener") if "callOpener" in payload else payload.get("call_opener")
    if "callHook" in payload or "call_hook" in payload:
        profile.call_hook = payload.get("callHook") if "callHook" in payload else payload.get("call_hook")
    if "closingAsk" in payload or "closing_ask" in payload:
        profile.closing_ask = payload.get("closingAsk") if "closingAsk" in payload else payload.get("closing_ask")
    if "customRules" in payload or "custom_rules" in payload:
        profile.custom_rules = payload.get("customRules") if "customRules" in payload else payload.get("custom_rules")
    if "demoScript" in payload or "demo_script" in payload:
        profile.demo_script = payload.get("demoScript") if "demoScript" in payload else payload.get("demo_script")
    
    await db.commit()
    return {
        "status": "ok",
        "message": "Company profile updated",
        "callerId": profile.caller_id,
        "caller_id": profile.caller_id,
        "name": profile.name
    }

# Knowledge Sources & RAG
@router.get("/sources", response_model=list[dict])
async def list_sources(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(KnowledgeSource).order_by(KnowledgeSource.created_at.desc()))
    sources = result.scalars().all()
    return [{
        "id": s.id,
        "name": s.name,
        "type": s.type,
        # An uploaded file's whole text is only needed for indexing; the list shows the start.
        "value": (s.value or "")[:300] if s.type == "File upload" else s.value,
        "status": s.status or "indexed",
        "synced": s.synced or "Just now",
        "chunkCount": s.chunk_count or 0,
        "lastError": s.last_error,
        "crawledAt": s.crawled_at.isoformat() if s.crawled_at else None
    } for s in sources]

@router.post("/sources", response_model=dict)
async def add_source(
    req: KnowledgeSourceSchema,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    source = KnowledgeSource(
        id=f"k_{uuid.uuid4().hex[:6]}",
        name=req.name,
        type=req.type,
        value=req.value,
        status="pending",
        synced="Just now",
        chunk_count=0
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)
    
    # Schedule background crawler & embedding worker
    background_tasks.add_task(crawl_and_index_source_task, source.id, AsyncSessionLocal)
    return {
        "id": source.id,
        "status": "pending",
        "message": "Knowledge source added. Background indexing and vector generation started."
    }

@router.post("/sources/upload", response_model=dict)
async def upload_source(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    """A PDF, Word, text, Markdown or CSV file for the AI's knowledge. Its text is indexed like
    any other source; the file itself is not kept."""
    from app.services.document_text import MAX_BYTES, extract_text

    data = await file.read(MAX_BYTES + 1)
    try:
        text = extract_text(file.filename or "", data)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    source = KnowledgeSource(
        id=f"k_{uuid.uuid4().hex[:6]}",
        name=(name or file.filename or "Uploaded file").strip()[:200],
        type="File upload",
        value=text,
        status="pending",
        synced="Just now",
        chunk_count=0,
    )
    db.add(source)
    await db.commit()
    background_tasks.add_task(crawl_and_index_source_task, source.id, AsyncSessionLocal)
    return {"id": source.id, "status": "pending", "name": source.name, "characters": len(text),
            "message": "File added. Indexing started."}


@router.post("/sources/{source_id}/resync", response_model=dict)
async def resync_source(
    source_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(KnowledgeSource).where(KnowledgeSource.id == source_id))
    source = result.scalars().first()
    if not source:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
        
    source.status = "crawling"
    await db.commit()
    
    background_tasks.add_task(crawl_and_index_source_task, source.id, AsyncSessionLocal)
    return {"id": source.id, "status": "crawling", "message": "Re-crawling and re-indexing triggered."}

@router.delete("/sources/{source_id}", response_model=dict)
async def delete_source(source_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(KnowledgeSource).where(KnowledgeSource.id == source_id))
    source = result.scalars().first()
    if not source:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
        
    await db.delete(source)
    await db.commit()
    return {"status": "ok", "message": "Knowledge source and associated vector chunks removed"}

@router.get("/sources/{source_id}/chunks", response_model=list[dict])
async def get_source_chunks(source_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.source_id == source_id)
        .order_by(KnowledgeChunk.chunk_index.asc())
    )
    chunks = result.scalars().all()
    return [{
        "id": c.id,
        "sourceId": c.source_id,
        "title": c.title,
        "content": c.content,
        "chunkIndex": c.chunk_index,
        "url": c.url,
        "hasEmbedding": c.embedding is not None,
        "createdAt": c.created_at.isoformat() if c.created_at else None
    } for c in chunks]

@router.post("/sources/test-query", response_model=dict)
async def test_knowledge_search(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    query = payload.get("query", "")
    top_k = payload.get("top_k", 3)
    if not query:
        raise HTTPException(status_code=400, detail="Query string is required")
        
    matches = await search_knowledge(db, query=query, top_k=top_k)
    return {
        "query": query,
        "matches": matches,
        "count": len(matches)
    }


# Services
@router.get("/services", response_model=list[dict])
async def list_services(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Service))
    services = result.scalars().all()
    return [{
        "id": s.id,
        "name": s.name,
        "ideal": s.ideal,
        "desc": s.desc
    } for s in services]

@router.put("/services")
@router.post("/services")
async def save_services(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    services_list = payload.get("services", [])
    await db.execute(delete(Service))
    for s in services_list:
        name = (s.get("name") or "").strip()
        desc = (s.get("desc") or "").strip()
        ideal = (s.get("ideal") or "").strip()
        if name:
            sid = s.get("id") or f"sv_{uuid.uuid4().hex[:6]}"
            db.add(Service(id=sid, name=name, desc=desc, ideal=ideal))
    await db.commit()
    return {"status": "ok", "message": f"{len(services_list)} services saved successfully"}

# FAQs
@router.get("/faqs", response_model=list[dict])
async def list_faqs(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(FAQ))
    faqs = result.scalars().all()
    return [{
        "id": f.id,
        "q": f.question,
        "a": f.answer
    } for f in faqs]

@router.put("/faqs")
@router.post("/faqs")
async def save_faqs(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    faqs_list = payload.get("faqs", [])
    await db.execute(delete(FAQ))
    saved_count = 0
    for item in faqs_list:
        q = (item.get("q") or item.get("question") or "").strip()
        a = (item.get("a") or item.get("answer") or "").strip()
        if q and a:
            faq_id = item.get("id") or f"f_{uuid.uuid4().hex[:6]}"
            db.add(FAQ(id=faq_id, question=q, answer=a))
            saved_count += 1
    await db.commit()
    return {"status": "ok", "message": f"{saved_count} FAQs saved successfully"}

# Notifications
@router.get("/notifications", response_model=list[dict])
async def list_notifications(request: Request, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import or_

    from app.core.auth_middleware import current

    me = str(current(request).get("operator_id") or "")
    mine = or_(Notification.operator_id.is_(None), Notification.operator_id == me) if me else Notification.operator_id.is_(None)
    result = await db.execute(select(Notification).where(mine).order_by(Notification.created_at.desc()).limit(100))
    notifs = result.scalars().all()
    return [{
        "id": n.id,
        "text": n.text,
        "time": n.time,
        "unread": n.unread,
        "type": n.type,
        "link": n.link if isinstance(n.link, dict) else None,
        "at": n.created_at.isoformat() + "Z" if n.created_at else None,
    } for n in notifs]


# ── Calling rules (compliance mode, hours policy and per-day schedule) ──────
@router.get("/compliance")
async def get_compliance(db: AsyncSession = Depends(get_db)):
    from app.services.compliance import clean_schedule, enforcement_mode, load_rules, schedule_from_profile

    prof = (await db.execute(select(CompanyProfile).limit(1))).scalars().first()
    rules = await load_rules(db)
    policy = (getattr(prof, "call_hours_policy", None) or "respectful").lower()
    return {
        "mode": await enforcement_mode(db),
        "policy": policy if policy in ("respectful", "legal", "custom") else "respectful",
        "schedule": clean_schedule(rules["schedule"]) if rules.get("schedule") else schedule_from_profile(prof),
        "timezone": getattr(prof, "timezone", None) or "Europe/London",
    }


@router.put("/compliance")
async def set_compliance(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)):
    """mode: block | warn | off (opted-out numbers are refused in every mode).
    policy: respectful | legal | custom; schedule: per-day open days and hours (weekends allowed)."""
    from app.services.compliance import clean_schedule, save_rules

    patch: Dict[str, Any] = {}
    if "mode" in payload:
        mode = str(payload.get("mode") or "").lower()
        if mode not in ("block", "warn", "off"):
            raise HTTPException(status_code=400, detail="mode must be block, warn or off")
        patch["mode"] = mode
    if "schedule" in payload:
        patch["schedule"] = clean_schedule(payload.get("schedule"))
    if patch:
        await save_rules(db, patch)
    policy = str(payload.get("policy") or "").lower()
    if policy:
        if policy not in ("respectful", "legal", "custom"):
            raise HTTPException(status_code=400, detail="policy must be respectful, legal or custom")
        prof = (await db.execute(select(CompanyProfile).limit(1))).scalars().first()
        if prof:
            prof.call_hours_policy = policy
    await db.commit()
    return await get_compliance(db)
