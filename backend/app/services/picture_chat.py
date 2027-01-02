"""Pictures in the Social chat: which post is open beside it, and the tool that changes that post's picture or draws a new one."""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from sqlalchemy.future import select

from app.models.models import SocialPost
from app.services.assistant_engine import Turn, fence, tool

PROMPT = (" PICTURES: you CAN make and change post pictures, whatever an earlier answer in this chat says. The app draws finished graphics with a headline, brand colours and the company's real logo. "
          "Never say you can't create images, never write an image brief for someone else, and never ask them to hire or tell a designer. "
          "To change the picture of a post, or to draw a different one for a post that exists, use make_picture. "
          "When they ask for an image and the calendar has no post it belongs to, use plan_posts with all of their text: the new post is made together with its picture.")

TOOL = tool("make_picture", "USE when the person wants a post's picture changed (colours, words on it, light, objects, background, style) or a new picture drawn for a post that exists. "
            "Works on the open post unless they name another. Photos attached to the message are put into the picture. Never use plan_posts for a picture-only request.",
            {"request": {"type": "string", "description": "What the picture should show or what to change, in the person's own words. For a long message give a short summary: their full message is used."},
             "action": {"type": "string", "enum": ["change", "new"], "description": "change: keep this picture and alter part of it. new: draw a different picture from scratch."},
             "post": {"type": "string", "description": "a few words from the headline, only when they mean a post other than the open one"}}, ["request", "action"])


def _front(ws: Dict[str, Any]) -> List[str]:
    """The posts at the front of the carousel, one for each network shown."""
    return [str(i) for i in (ws.get("frontPostIds") or [])[:8] if i]


def focus_line(ws: Optional[Dict[str, Any]]) -> str:
    """For the assistant: the post open or selected beside the chat, and whether its picture was clicked."""
    ws = ws if isinstance(ws, dict) else {}
    pid = str(ws.get("focusPostId") or "")
    row = next((p for p in ws.get("posts") or [] if isinstance(p, dict) and pid and str(p.get("id")) == pid), None)
    if not row:
        front = [p for p in ws.get("posts") or [] if isinstance(p, dict) and str(p.get("id")) in _front(ws)]
        if not front:
            return ""
        which = "“this post” and “this picture” mean it" if len(front) == 1 else "for “this post” or “this picture”, ask which one unless they name its subject or network"
        return f"\nNo post is clicked. At the front of the carousel, {which}: " + "; ".join(
            f"{re.sub(r'[^a-z]', '', str(p.get('channel') or '').lower())[:12]} " + fence(str(p.get("headline") or "")[:120]) for p in front)
    picture = "It has a picture." if row.get("hasPicture") else "It has no picture yet."
    clicked = " They clicked its picture, so “this”, “it” and a change without a subject mean the picture." if ws.get("focusPart") == "picture" else ""
    return (f"\nOne post is selected beside this chat, for {re.sub(r'[^a-z]', '', str(row.get('channel') or '').lower())[:12]}. {picture}{clicked} “This post” and “the image” mean this one. Its headline: "
            + fence(str(row.get("headline") or "")[:160]))


async def _find(t: Turn, words: str) -> List[SocialPost]:
    """The posts whose headline has all the main words given, those not yet published first."""
    keys = [w for w in re.findall(r"[^\W_]{3,}", words.lower()) if w not in ("the", "post", "picture", "image", "for", "and", "day")][:6]
    if not keys:
        return []
    q = select(SocialPost).where(SocialPost.status.notin_(["published", "publishing"]))
    for k in keys:
        q = q.where(SocialPost.title.ilike(f"%{k}%"))
    return list((await t.db.execute(q.order_by(SocialPost.due_at_ms.desc().nullslast()).limit(3))).scalars().all())


async def make_picture(t: Turn, args: Dict[str, Any]) -> None:
    from app.services.social_rules import ai_refusal

    t0 = time.time()
    said = t.message.strip()
    short = str(args.get("request") or "").strip()
    request = (said if len(said) > 300 or not short else short)[:4000]
    if refused := await ai_refusal(["ai_image"]):
        t.notes.append(f"{refused} Say so; an admin can change it in the company's rules.")
        return
    focus, named = str(t.workspace.get("focusPostId") or ""), str(args.get("post") or "").strip()[:120]
    found = await _find(t, named) if named else []
    post = await t.db.get(SocialPost, focus) if focus and (not named or any(p.id == focus for p in found)) else None
    if not post and len(found) == 1:
        post = found[0]
    front = _front(t.workspace)
    if not post and not named and len(front) == 1 and len(said) <= 300:  # a long paste is a new post, not a change to this one
        post = await t.db.get(SocialPost, front[0])
    if not post:
        if len(found) > 1:
            t.notes.append("More than one post fits. Ask which one they mean: " + "; ".join(fence((p.title or "")[:80]) for p in found))
        else:
            t.notes.append("No post is selected and none on the calendar matches. If they gave text or a topic for a post, call plan_posts now with all of it: the post is made with its picture. "
                           "If they meant a post that exists, ask them to click it in the carousel or name it.")
        t.step("Looked for the post", "none chosen yet", t0)
        return
    if post.status in ("published", "publishing"):
        t.notes.append("That post has already gone out, so its picture can't change. Offer a new post on the same subject.")
        return
    if post.gen_state in ("queued", "writing", "imaging"):
        t.notes.append("That post is still being made. Ask them to try again when its picture is there, in a minute or two.")
        return
    mode = "edit" if args.get("action") != "new" and post.image_url else "new"
    auto = post.id == focus  # they asked for it on the post in front of them: the card starts at once, like the Redraw button
    from app.api.plugin_assistant import _attached

    photos = [p["id"] for p in _attached(t.workspace)]
    title = "Change this picture" if mode == "edit" else "Draw a new picture"
    t.propose("picture", title, f"For “{(post.title or 'your post')[:80]}”. {'Your photo goes into it. ' if len(photos) == 1 else 'Your photos go into it. ' if photos else ''}Uses one AI picture credit.",
              {"post_id": post.id, "mode": mode, "request": request, "auto": auto, **({"pictures": photos} if photos else {})})
    t.step("Prepared the picture", request[:80], t0)
    now = "It is being drawn now and appears on the post in a minute or two" if auto else "It is drawn when they press the button on the card"
    t.notes.append(f"A card to {'change the picture' if mode == 'edit' else 'draw a new picture'} is on screen. {now}. Say that in one or two short sentences. Do not say it is finished, and do not write an image brief."
                   + (" The picture version before this one stays in the post's version history." if mode == "edit" else "")
                   + await _logo_note(t, request))


async def _logo_note(t: Turn, request: str) -> str:
    from app.api.scheduler import _logo_settings
    from app.services import brand_kit
    from app.services.picture_studio import wants_logo

    if not wants_logo(request) or (await _logo_settings(t.db))["url"] or (await brand_kit.load(t.db)).get("logoUrl"):
        return ""
    return " They asked for their logo but none is uploaded: tell them to add it on the Brand look page, because the real file is used and a logo is never invented."
