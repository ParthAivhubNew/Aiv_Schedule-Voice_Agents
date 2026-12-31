"""Social tools around the posts: media library, bulk import, client reports, listening, tracked links,
test mode and the learned brand style. The public pieces (short-link redirect, shared report page) are in
public_router: they need no sign-in."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.models import SocialListenTopic, SocialMedia, SocialMention, SocialPost, SocialReport, SocialReportRun
from app.services import social_import as SI
from app.services import social_library as SL
from app.services import social_listening as LS
from app.services import social_reports as SR

logger = logging.getLogger("scheduler_tools")

router = APIRouter(prefix="/scheduler", tags=["Post Scheduler"])
public_router = APIRouter(tags=["Social public links"])


def _by(request: Request) -> str:
    return str((getattr(request.state, "auth", None) or {}).get("operator_id", "") or "")


def _org(request: Request) -> str:
    from app.core.tenancy import current_org

    return current_org()


# ── Brand kit: one look for every post picture ─────────────────────────────
@router.get("/brand-kit")
async def brand_kit_get(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import brand_kit as BK

    row = await BK._row(db)
    saved = isinstance((row.data or {}).get("brandKit") if isinstance(row.data, dict) else None, dict)
    return {"kit": await BK.load(db), "saved": saved, "templates": [{"id": i, "name": n, "note": t} for i, n, t in BK.TEMPLATES], "positions": list(BK.POSITIONS),
            "presets": [{"id": i, "name": n, "colours": c} for i, n, c in BK.PRESETS]}


@router.put("/brand-kit")
async def brand_kit_put(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import brand_kit as BK

    try:
        return {"kit": await BK.save(db, payload)}
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@router.put("/brand-kit/networks/{platform}")
async def brand_kit_network(platform: str, payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Where the logo sits on every coming post of one network; {"logo": null} goes back to the company's spot."""
    from app.services import brand_kit as BK
    from app.services.social_publisher import TITLES, normalize_platform

    plat = normalize_platform(platform)
    if plat not in TITLES:
        raise HTTPException(status_code=404, detail="That network is not known.")
    if payload.get("logo") is not None and not BK.clean_place(payload["logo"]):
        raise HTTPException(status_code=422, detail="That logo position could not be read.")
    try:
        return {"kit": await BK.save_network(db, plat, payload.get("logo"))}
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@router.post("/brand-kit/website")
async def brand_kit_from_website(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Reads the company's website for its name, colour, logo and a footer line. Nothing is saved: the person checks it and saves."""
    from app.services import brand_kit as BK
    from app.services.safe_fetch import FetchRefused

    url, pasted = str(payload.get("url") or ""), str(payload.get("text") or "")[:20000]
    try:
        return await BK.from_website(url, pasted)
    except FetchRefused as err:  # only an empty or impossible address: everything else comes back as a result with a note
        raise HTTPException(status_code=422, detail=str(err))
    except Exception as err:
        logger.info(f"[brand kit] website scan failed: {err}")
        return {
            "name": "", "website": url.strip()[:200], "logoUrl": "", "logos": [], "primary": BK.DEFAULT_COLOUR, "palette": {}, "swatches": [],
            "footerText": "", "business": BK.business_from_text(pasted), "found": {"name": False, "logo": False, "colour": False, "about": bool(pasted.strip()), "products": False},
            "note": "We could not read that website. Add your logo and what you do by hand, or paste your About text below."}


@router.post("/brand-kit/documents")
async def brand_kit_documents(files: List[UploadFile] = File(...)) -> Dict[str, Any]:
    """Reads the company's own documents (PDF, Word, text) and pictures for its theme, when its website said little. Nothing is saved."""
    from app.services import brand_kit as BK

    blobs = []
    for f in files[:10]:
        blobs.append((f.filename or "", (await f.read())[: 10 * 1024 * 1024 + 1]))
    if not blobs:
        raise HTTPException(status_code=422, detail="Choose at least one file.")
    return BK.from_files(blobs)


@router.post("/brand-kit/preview")
async def brand_kit_preview(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """The kit as typed (not yet saved) on a post picture: the one given by `imageUrl`, else a `sample` scene ("light" or "dark"), else a plain backdrop."""
    import base64

    from app.services import brand_kit as BK
    from app.services.media_store import local_media_bytes
    from app.services.social_publisher import fetch_image_bytes

    kit = BK.clean(payload.get("kit") or {})
    pic = BK.sample_picture(payload["sample"] == "dark") if payload.get("sample") in ("light", "dark") else None
    shown = str(payload.get("imageUrl") or "")
    if shown.startswith("data:"):
        pic, _ = await fetch_image_bytes(shown)
    elif shown:
        pic, _ = local_media_bytes(shown)  # only a picture already in our own store: this route never fetches an address it was given
    pic = pic or BK.preview_backdrop(kit)
    logo, _ = local_media_bytes(kit["logoUrl"]) if kit["logoUrl"] else (None, "")
    done = pic if payload.get("sample") and not kit["enabled"] else BK.compose(pic, logo, kit)
    if not done:
        raise HTTPException(status_code=422, detail="That picture could not be read.")
    return {"image": "data:image/jpeg;base64," + base64.b64encode(done).decode()}


async def _post_brand_parts(post_id: str, db: AsyncSession):
    """(picture, logo, kit) for a post's own first picture, with the kit as it applies to that post."""
    from app.services import brand_kit as BK
    from app.services.media_store import local_media_bytes
    from app.services.social_publisher import fetch_image_bytes, normalize_platform, post_media

    post = (await db.execute(select(SocialPost).where(SocialPost.id == post_id))).scalars().first()
    if not post:
        raise HTTPException(status_code=404, detail="That post was not found.")
    kit = BK.kit_for(await BK.load(db), post.channel_options, normalize_platform((post.channels or ["linkedin"])[0]))
    first = next((m for m in post_media(post) if m["kind"] == "image"), None)
    if not first:
        raise HTTPException(status_code=422, detail="This post has no picture.")
    pic, _ = await fetch_image_bytes(first["url"])
    if not pic:
        raise HTTPException(status_code=422, detail="That picture could not be read.")
    logo, _ = local_media_bytes(kit["logoUrl"]) if kit["logoUrl"] else (None, "")
    return pic, logo, kit


@router.post("/posts/{post_id}/brand-preview")
async def post_brand_preview(post_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """This post's own first picture with the saved kit on it, the way it will go out. Display only: the post is not changed."""
    import base64

    from app.services import brand_kit as BK

    done = await asyncio.to_thread(BK.compose, *await _post_brand_parts(post_id, db))
    if not done:
        raise HTTPException(status_code=422, detail="That picture could not be read.")
    return {"image": "data:image/jpeg;base64," + base64.b64encode(done).decode()}


@router.post("/posts/{post_id}/brand-layout")
async def post_brand_layout(post_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """What the screen needs to let the person drag the logo on this post's picture. Nothing is changed."""
    import base64

    from app.services import brand_kit as BK

    parts = await _post_brand_parts(post_id, db)
    out = BK.logo_layout(*parts)
    if not out:
        raise HTTPException(status_code=422, detail="Add your logo under Brand look first.")
    return {**out, "base": "data:image/jpeg;base64," + base64.b64encode(out["base"]).decode(),
            "logo": "data:image/png;base64," + base64.b64encode(out["logo"]).decode()}


# ── Media library ───────────────────────────────────────────────────────────
@router.get("/library")
async def library_list(kind: str = "", q: str = "", tag: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    stmt = select(SocialMedia).order_by(SocialMedia.created_at.desc()).limit(500)
    if kind in ("image", "video"):
        stmt = stmt.where(SocialMedia.kind == kind)
    rows = (await db.execute(stmt)).scalars().all()
    needle, tag = q.strip().lower(), tag.strip().lower()
    if needle:
        rows = [m for m in rows if needle in (m.name or "").lower() or needle in (m.alt_text or "").lower()
                or any(needle in t for t in m.tags or [])]
    if tag:
        rows = [m for m in rows if tag in (m.tags or [])]
    counts = await SL.usage(db)
    tags = sorted({t for m in rows for t in (m.tags or [])})
    return {"items": [SL.view(m, SL.used_by(m, counts)) for m in rows], "tags": tags,
            "limits": {"imageMb": SL.MS.MAX_IMAGE_BYTES // (1024 * 1024), "videoMb": SL.MS.MAX_VIDEO_BYTES // (1024 * 1024)}}


@router.post("/library/upload")
async def library_upload(request: Request, files: List[UploadFile] = File(...), tags: str = Form(""),
                         db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    if len(files) > 20:
        raise HTTPException(status_code=400, detail="Upload up to 20 files at a time.")
    added, errors = [], []
    for f in files:
        try:
            url, size = await SL.MS.store_upload(f, f.content_type or "")
            row = await SL.add_file(db, url, size=size, name=(f.filename or "")[:200], source="upload", by=_by(request),
                                    tags=SL.clean_tags(tags))
            added.append(SL.view(row))
        except ValueError as err:
            errors.append({"name": f.filename or "file", "error": str(err)})
    await db.commit()
    if not added and errors:
        raise HTTPException(status_code=400, detail=errors[0]["error"])
    return {"items": added, "errors": errors}


@router.post("/library/import-url")
async def library_import_url(payload: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        row = await SL.import_remote(db, str(payload.get("url") or ""), by=_by(request), source="upload")
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    await db.commit()
    return {"item": SL.view(row)}


@router.patch("/library/{media_id}")
async def library_edit(media_id: str, payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialMedia, media_id)
    if not row:
        raise HTTPException(status_code=404, detail="That file is no longer in the library.")
    if "name" in payload:
        row.name = str(payload.get("name") or "").strip()[:200]
    if "alt" in payload:
        row.alt_text = str(payload.get("alt") or "").strip()[:1000]
    if "tags" in payload:
        row.tags = SL.clean_tags(payload.get("tags"))
    await db.commit()
    return {"item": SL.view(row, SL.used_by(row, await SL.usage(db)))}


@router.delete("/library/{media_id}")
async def library_delete(media_id: str, force: bool = False, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialMedia, media_id)
    if not row:
        raise HTTPException(status_code=404, detail="That file is no longer in the library.")
    used = SL.used_by(row, await SL.usage(db))
    if used and not force:
        raise HTTPException(status_code=409, detail=f"{used} post{'s' if used != 1 else ''} not yet published use this file. "
                                                    "Remove it from them first, or delete it anyway.")
    await db.delete(row)
    await db.commit()
    # The file itself stays: published posts and posts that still use it keep working.
    return {"status": "ok"}


# ── Bulk import ─────────────────────────────────────────────────────────────
async def _now_local(db: AsyncSession) -> datetime:
    import zoneinfo

    from app.services.org_settings import org_timezone

    return datetime.now(zoneinfo.ZoneInfo(await org_timezone(db)))


@router.get("/import/template")
async def import_template() -> Dict[str, Any]:
    return {"filename": "social-posts-template.csv", "csv": SI.template_csv(), "columns": SI.TEMPLATE_HEADERS,
            "maxRows": SI.MAX_ROWS}


async def _checked_rows(db: AsyncSession, raw_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The file checks, plus a note on rows for a network no account can post to yet: those are saved as drafts."""
    from app.api.scheduler import _missing_networks, _publishable_networks

    rows = SI.check_rows(raw_rows, await _now_local(db))
    can = await _publishable_networks(db)
    for r in rows:
        r["draftOnly"] = [c for c in r["channels"] if _missing_networks([c], can)]
        if r["draftOnly"] and not r["issues"]:
            names = " and ".join(SI.TITLES.get(c, c) for c in r["draftOnly"])
            r["notes"].append(f"No {names} account is connected, so this is saved as a draft. Connect one under Accounts to approve and publish it.")
    return rows


@router.post("/import/check")
async def import_check(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    raw = await file.read(SI.MAX_FILE_BYTES + 1)
    try:
        rows = SI.read_table(raw, file.filename or "")
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    checked = await _checked_rows(db, rows)
    return {"rows": checked, "summary": _import_summary(checked)}


def _import_summary(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    ok = [r for r in rows if not r["issues"]]
    return {"rows": len(rows), "ready": len(ok), "problems": len(rows) - len(ok),
            "posts": sum(len(r["channels"]) for r in ok), "aiWritten": sum(len(r["channels"]) for r in ok if not r["text"])}


@router.post("/import/commit")
async def import_commit(payload: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Save the rows that pass the checks (checked again here). approve=true schedules them straight away."""
    from app.api.scheduler import _after_status_change, _apply_due
    from app.services import generation_queue as gen_queue
    from app.services.org_settings import org_timezone

    sent = payload.get("rows") or []
    if not isinstance(sent, list) or not sent:
        raise HTTPException(status_code=400, detail="Nothing to import.")
    if len(sent) > SI.MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Import up to {SI.MAX_ROWS} rows at a time.")
    raw_rows = [{"date": r.get("date"), "time": r.get("time"), "channels": ",".join(r.get("channels") or []),
                 "text": r.get("text"), "title": r.get("title"), "topic": r.get("topic"),
                 "media": ",".join(r.get("media") or []), "first_comment": r.get("firstComment"),
                 "alt_text": r.get("altText"), "subreddit": r.get("subreddit")} for r in sent if isinstance(r, dict)]
    rows = await _checked_rows(db, raw_rows)
    for r, original in zip(rows, sent):
        r["row"] = original.get("row") or r["row"]
    ok = [r for r in rows if not r["issues"]]
    to_write = [r for r in ok if not r["text"]]
    if to_write:
        from app.models.models import CompanyProfile
        from app.services.credits import can_start

        prof = (await db.execute(select(CompanyProfile).where(CompanyProfile.id == "default"))).scalars().first()
        if not prof or not (prof.name or "").strip():
            raise HTTPException(status_code=400, detail="Add your company name under Accounts before the AI writes posts.")
        allowed, why = await can_start(db, "ai_post")
        if not allowed:
            raise HTTPException(status_code=402, detail=why)
    approve = bool(payload.get("approve"))
    tz = await org_timezone(db)
    created, failed, groups = [], [], []
    drafts = 0
    for r in ok:
        try:
            media = []
            for url in r["media"]:
                m = await SL.import_remote(db, url, by=_by(request))
                media.append(SL.item(m, r["altText"] if not media else None))
        except ValueError as err:
            failed.append({"row": r["row"], "error": str(err)})
            continue
        ids = []
        for ch in r["channels"]:
            pid = f"v2_{uuid.uuid4().hex[:8]}_{uuid.uuid4().hex[:6]}"
            post = SocialPost(id=pid, title=(r["title"] or SI.default_title(r))[:300], copy=r["text"], channels=[ch],
                              status="approved" if approve and r["text"] and ch not in r["draftOnly"] else "awaiting_approval", time=r["time"],
                              theme="Imported", source="import", media=media,
                              first_comment=r["firstComment"] or None, alt_text=r["altText"] or None,
                              channel_options={"reddit": {"subreddit": r["subreddit"], "flair": ""}} if ch == "reddit" else {})
            post.image_url = next((m["url"] for m in media if m["kind"] == "image"), None)
            _apply_due(post, {"date": r["date"], "time": r["time"]}, tz)
            _after_status_change(post, None, content_changed=False)
            db.add(post)
            ids.append(pid)
            created.append(pid)
            drafts += ch in r["draftOnly"]
        if not r["text"] and ids:
            groups.extend({"post_ids": [pid], "plan": r["topic"], "headline": r["title"] or r["topic"], "channel": ch,
                           "date": r["date"], "skip_image": bool(media)} for pid, ch in zip(ids, r["channels"]))
    await db.flush()
    if groups:
        await gen_queue.enqueue(db, groups, options={"batch": f"b_{uuid.uuid4().hex[:10]}", "by": _by(request),
                                                     "started": datetime.utcnow().isoformat()})
    await db.commit()
    skipped = [{"row": r["row"], "error": "; ".join(r["issues"])} for r in rows if r["issues"]]
    return {"status": "ok", "created": len(created), "postIds": created, "aiWriting": len(groups), "drafts": drafts,
            "failed": failed + skipped}


# ── Reports ─────────────────────────────────────────────────────────────────
@router.get("/reports")
async def reports_list(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    rows = (await db.execute(select(SocialReport).order_by(SocialReport.created_at.desc()))).scalars().all()
    from app.core import mailer

    return {"reports": [SR.view(r) for r in rows], "emailReady": mailer.configured()}


@router.get("/reports/history")
async def reports_history(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    rows = (await db.execute(select(SocialReportRun).order_by(SocialReportRun.created_at.desc()).limit(100))).scalars().all()
    return {"runs": [SR.run_view(r) for r in rows]}


@router.post("/reports")
async def reports_create(payload: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        fields = SR.clean(payload)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    row = SocialReport(id=f"rep_{uuid.uuid4().hex[:10]}", created_by=_by(request), **fields)
    db.add(row)
    await db.commit()
    return {"report": SR.view(row), "link": SR.share_url(row, _org(request))}


@router.put("/reports/{report_id}")
async def reports_update(report_id: str, payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialReport, report_id)
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")
    try:
        for k, v in SR.clean(payload, row).items():
            setattr(row, k, v)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    await db.commit()
    return {"report": SR.view(row)}


@router.delete("/reports/{report_id}")
async def reports_delete(report_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialReport, report_id)
    if row:
        await db.delete(row)
        await db.commit()
    return {"status": "ok"}


@router.get("/reports/{report_id}/preview")
async def reports_preview(report_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialReport, report_id)
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")
    data = await SR.build(db, row)
    return {"html": SR.page(row, data), "link": SR.share_url(row, _org(request)), "period": SR.period_label(data)}


@router.post("/reports/{report_id}/send")
async def reports_send(report_id: str, payload: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services.org_settings import clean_emails

    row = await db.get(SocialReport, report_id)
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")
    to = clean_emails(payload.get("to")) if payload.get("to") else None
    res = await SR.send(db, row, _org(request), to)
    if not res["sent"]:
        raise HTTPException(status_code=400, detail=res["error"] or "The report could not be sent.")
    return {"status": "ok", **res, "report": SR.view(row)}


@router.post("/posts/{post_id}/results/link")
async def post_results_link(post_id: str, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """A link anyone can open (no sign-in) that always shows this post's latest numbers."""
    if not await db.get(SocialPost, post_id):
        raise HTTPException(status_code=404, detail="Post not found.")
    from datetime import datetime as _dt

    return {"link": SR.post_share_url(post_id, _org(request)), "expiresAt": _dt.utcfromtimestamp(SR.new_link_expiry()).isoformat() + "Z"}


@router.post("/posts/{post_id}/results/send")
async def post_results_send(post_id: str, payload: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Email one post's results. The email says when the numbers are from and links to the live page."""
    from app.api.scheduler_insights import post_results
    from app.core import mailer
    from app.services.org_settings import clean_emails, org_timezone

    to = clean_emails(payload.get("to"))
    if not to:
        raise HTTPException(status_code=400, detail="Add at least one valid email address.")
    if len(to) > SR.MAX_RECIPIENTS:
        raise HTTPException(status_code=400, detail=f"Up to {SR.MAX_RECIPIENTS} people at a time.")
    if not mailer.configured():
        raise HTTPException(status_code=400, detail="Email sending is not set up yet. Ask Outreach support.")
    res = await post_results(post_id, db)
    tz, name = await org_timezone(db), await SR.company(db)
    note = str(payload.get("note") or "").strip()[:1000]
    msg = mailer.render(
        f"{name}: results for {res.get('title') or 'a post'}",
        [SR.e(note).replace("\n", "<br>")] if note else [f"Here is how {SR.e(name)}'s post did."],
        extra_html=SR.post_sections(res), button={"label": "Open the live results", "url": SR.post_share_url(post_id, _org(request))},
        note=SR.asof_line(res.get("asOf"), tz, expires=SR.new_link_expiry()), reason=f"You are getting this because {SR.e(name)} shared a post's results with you.")
    sent = 0
    for addr in to:
        out = await mailer.send_system_email(addr, f"{name}: results for {res.get('title') or 'a post'}", msg["html"], msg["text"])
        sent += 1 if out.get("ok") else 0
    if not sent:
        raise HTTPException(status_code=400, detail="The email could not be sent. Try again later.")
    return {"status": "ok", "sent": sent, "failed": len(to) - sent}


@public_router.get("/scheduler/post-results-view", response_class=HTMLResponse)
async def post_results_view(t: str = "") -> HTMLResponse:
    from app.api.scheduler_insights import post_results
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.public_api import links
    from app.services.approval_mail import _page
    from app.services.org_settings import org_timezone

    data = links.read_token(t, "social_post_results")
    if not data:
        return HTMLResponse(_page("Link not valid", "<h1>This results link is no longer valid</h1>"
                                  "<div class='sub'>Ask the sender for a new link.</div>"), status_code=404)
    with org_scope(data["o"]):
        async with AsyncSessionLocal() as db:
            try:
                res = await post_results(data["i"], db)
            except HTTPException:
                return HTMLResponse(_page("Post removed", "<h1>This post was removed</h1>"), status_code=404)
            return HTMLResponse(SR.post_page(res, await SR.company(db), await org_timezone(db), expires=data.get("x")))


@public_router.get("/scheduler/report-view", response_class=HTMLResponse)
async def report_view(t: str = "") -> HTMLResponse:
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.public_api import links
    from app.services.approval_mail import _page

    data = links.read_token(t, "social_report")
    if not data:
        return HTMLResponse(_page("Link not valid", "<h1>This report link is no longer valid</h1>"
                                  "<div class='sub'>Ask the sender for a new link.</div>"), status_code=404)
    with org_scope(data["o"]):
        async with AsyncSessionLocal() as db:
            row = await db.get(SocialReport, data["i"])
            if not row:
                return HTMLResponse(_page("Report removed", "<h1>This report was removed</h1>"), status_code=404)
            return HTMLResponse(SR.page(row, await SR.build(db, row), expires=data.get("x")))


# ── Listening ───────────────────────────────────────────────────────────────
@router.get("/listening")
async def listening_overview(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import SocialAccount

    topics = (await db.execute(select(SocialListenTopic).order_by(SocialListenTopic.created_at))).scalars().all()
    counts = dict((await db.execute(select(SocialMention.topic_id, func.count(SocialMention.id))
                                    .where(SocialMention.status == "new").group_by(SocialMention.topic_id))).all())
    accounts = (await db.execute(select(SocialAccount))).scalars().all()
    states = await LS.source_states(db, accounts)
    return {"topics": [LS.topic_view(t, counts.get(t.id, 0)) for t in topics], "sources": {s: v == "on" for s, v in states.items()},
            "states": states, "maxTopics": LS.MAX_TOPICS, "starters": await LS.starters(db) if len(topics) < LS.MAX_TOPICS else {},
            "ready": bool(topics) or "on" in states.values()}


@router.post("/listening/phrases")
async def listening_phrases(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    try:
        phrases = await LS.suggest_phrases(db)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    if not phrases:
        raise HTTPException(status_code=503, detail="The AI could not suggest phrases just now. Try again, or type your own.")
    return {"phrases": phrases}


@router.post("/listening/mentions/{mention_id}/reply")
async def listening_reply(mention_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    m = await db.get(SocialMention, mention_id)
    if not m:
        raise HTTPException(status_code=404, detail="That post is not here any more.")
    reply = await LS.suggest_reply(db, m)
    if not reply:
        raise HTTPException(status_code=503, detail="The AI could not write a reply just now. Try again, or write your own.")
    return {"reply": reply}


@router.post("/listening/topics")
async def listening_create(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    if (await db.execute(select(func.count(SocialListenTopic.id)))).scalar() >= LS.MAX_TOPICS:
        raise HTTPException(status_code=400, detail=f"Up to {LS.MAX_TOPICS} topics. Remove one first.")
    try:
        fields = LS.clean_topic(payload)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    row = SocialListenTopic(id=f"lt_{uuid.uuid4().hex[:10]}", checked={}, last_error={}, **fields)
    db.add(row)
    await db.commit()
    res = await LS.check_topic(db, row, force=True)
    return {"topic": LS.topic_view(row, res["new"]), "found": res["new"]}


@router.put("/listening/topics/{topic_id}")
async def listening_update(topic_id: str, payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialListenTopic, topic_id)
    if not row:
        raise HTTPException(status_code=404, detail="Topic not found.")
    try:
        for k, v in LS.clean_topic(payload, row).items():
            setattr(row, k, v)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    await db.commit()
    return {"topic": LS.topic_view(row)}


@router.delete("/listening/topics/{topic_id}")
async def listening_delete(topic_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from sqlalchemy import delete

    row = await db.get(SocialListenTopic, topic_id)
    if row:
        await db.delete(row)
        await db.execute(delete(SocialMention).where(SocialMention.topic_id == topic_id))
        await db.commit()
    return {"status": "ok"}


@router.post("/listening/topics/{topic_id}/check")
async def listening_check(topic_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    row = await db.get(SocialListenTopic, topic_id)
    if not row:
        raise HTTPException(status_code=404, detail="Topic not found.")
    res = await LS.check_topic(db, row, force=True)
    return {"found": res["new"], "errors": res["errors"], "topic": LS.topic_view(row)}


MARK_ALL_CAP = 5000


def _mention_filter(q, topic: str = "", source: str = "", status: str = "", kind: str = ""):
    """The mentions a list shows: the same filter for the list, its count and "mark all"."""
    if topic:
        q = q.where(SocialMention.topic_id == topic)
    if source:
        q = q.where(SocialMention.source == source)
    if kind:
        q = q.where(SocialMention.topic_id.in_(select(SocialListenTopic.id).where(SocialListenTopic.kind == kind)))
    if status in ("new", "seen", "ignored"):
        return q.where(SocialMention.status == status)
    return q.where(SocialMention.status != "ignored")


@router.get("/listening/mentions")
async def listening_mentions(topic: str = "", source: str = "", status: str = "", kind: str = "", limit: int = 100,
                             offset: int = 0, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    q = _mention_filter(select(SocialMention), topic, source, status, kind)
    q = q.order_by(SocialMention.posted_at.desc().nullslast(), SocialMention.found_at.desc(), SocialMention.id)
    rows = (await db.execute(q.offset(max(0, offset)).limit(max(1, min(limit, 300))))).scalars().all()
    total = (await db.execute(_mention_filter(select(func.count(SocialMention.id)), topic, source, status, kind))).scalar() or 0
    per_topic = (await db.execute(_mention_filter(select(SocialMention.topic_id, func.count(SocialMention.id)), topic, source, status)
                                  .group_by(SocialMention.topic_id))).all()
    return {"mentions": [LS.view(m) for m in rows], "total": int(total), "byTopic": {t: int(n) for t, n in per_topic}}


@router.post("/listening/mentions/status")
async def listening_mark(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    status = str(payload.get("status") or "")
    if status not in ("new", "seen", "ignored"):
        raise HTTPException(status_code=400, detail="status must be new, seen or ignored.")
    if payload.get("all"):
        # Every mention the list's filter matches, not just the page on screen. Capped so one click stays quick.
        q = _mention_filter(select(SocialMention), str(payload.get("topic") or ""), str(payload.get("source") or ""),
                            str(payload.get("from_status") or ""), str(payload.get("kind") or ""))
        rows = (await db.execute(q.limit(MARK_ALL_CAP))).scalars().all()
        for m in rows:
            m.status = status
        await db.commit()
        return {"updated": len(rows)}
    ids = [str(i) for i in payload.get("ids") or []][:300]
    rows = (await db.execute(select(SocialMention).where(SocialMention.id.in_(ids)))).scalars().all() if ids else []
    for m in rows:
        m.status = status
    await db.commit()
    return {"updated": len(rows)}


@router.post("/listening/mentions/leads")
async def listening_leads(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    ids = [str(i) for i in payload.get("ids") or []][:200]
    if not ids:
        raise HTTPException(status_code=400, detail="Pick the mentions to add.")
    return await LS.add_to_leads(db, ids)


# ── AI video clips ──────────────────────────────────────────────────────────
@router.get("/videos")
async def videos_list(postId: str = "", db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import SocialVideoJob
    from app.services import credits, video_ai

    q = select(SocialVideoJob).order_by(SocialVideoJob.created_at.desc()).limit(30)
    if postId:
        q = q.where(SocialVideoJob.post_id == postId)
    rows = (await db.execute(q)).scalars().all()
    changed = False
    for j in rows:
        if video_ai.stale(j):  # its worker is gone (restart, another server): free it
            j.state, j.error = "failed", "The clip was interrupted. Nothing was charged; try again."
            await credits.release(db, [j.id])
            changed = True
    if changed:
        await db.commit()
    rate = (await credits.rates(db)).get(video_ai.CREDIT_ITEM, {})
    return {"available": bool(await video_ai.find_key(db)), "credits": rate.get("credits", 20),
            "lengths": list(video_ai.LENGTHS), "jobs": [video_ai.view(j) for j in rows]}


@router.post("/videos")
async def videos_start(payload: Dict[str, Any], request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import video_ai

    try:
        job = await video_ai.start(db, _org(request), payload, by=_by(request))
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except LookupError as err:
        raise HTTPException(status_code=503, detail=str(err))
    except PermissionError as err:
        raise HTTPException(status_code=402, detail=str(err))
    return {"job": video_ai.view(job)}


@router.get("/videos/{job_id}")
async def videos_get(job_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.models.models import SocialVideoJob
    from app.services import video_ai

    job = await db.get(SocialVideoJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="That clip is not known.")
    return {"job": video_ai.view(job)}


# ── Tracked links, test mode, learned style ─────────────────────────────────
@router.get("/settings/extras")
async def extras_get(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import social_links, social_test_mode

    return {"trackLinks": await social_links.org_default(db), "testMode": await social_test_mode.get(db),
            "shortLinkBase": social_links.short_base()}


@router.put("/settings/extras")
async def extras_put(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import social_links, social_test_mode

    if "trackLinks" in payload:
        await social_links.set_org_default(db, bool(payload["trackLinks"]))
        await db.commit()
    tm = payload.get("testMode")
    if isinstance(tm, dict):
        try:
            await social_test_mode.put(db, on=tm.get("on"), outcome=tm.get("outcome"))
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
    return await extras_get(db)


@router.get("/settings/look-examples")
async def look_examples_get() -> Dict[str, Any]:
    from app.services import look_examples as LE

    LE.start_if_needed()
    return {"looks": LE.ready()}


@router.post("/brand-voice/learn")
async def brand_voice_learn(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import ai_errors, brand_voice

    try:
        learned = await brand_voice.learn(db)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    except Exception as err:
        raise HTTPException(status_code=503, detail=await ai_errors.failure(str(err), "Learning your style"))
    return {"learned": learned}


@router.put("/brand-voice/learned")
async def brand_voice_learned(payload: Dict[str, Any], db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import brand_voice

    rules = payload.get("rules")
    cur = await brand_voice.set_learned(db, on=payload.get("on"), rules=rules if isinstance(rules, list) else None)
    if cur is None:
        raise HTTPException(status_code=404, detail="Nothing learned yet. Press Learn my style first.")
    return {"learned": cur}


# ── Public: tracked short links ─────────────────────────────────────────────
@public_router.get("/l/{code}")
async def short_link(code: str, request: Request):
    from app.services import social_links

    target = await social_links.follow(code, request.headers.get("user-agent", ""), request.headers.get("referer", ""))
    if not target:
        raise HTTPException(status_code=404, detail="This link is not valid.")
    return RedirectResponse(target, status_code=302, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer-when-downgrade"})
