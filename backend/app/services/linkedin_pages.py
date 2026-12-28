"""LinkedIn company and showcase pages: which ones a signed-in person manages, and posting to them.

Pages use a LinkedIn app of their own ("linkedin_page"): LinkedIn gives the Community Management API only to an app that has no
other product, so it cannot be the app behind personal profiles. Pages post through the versioned /rest API."""
from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

logger = logging.getLogger("linkedin_pages")

APP = "linkedin_page"
REST = "https://api.linkedin.com/rest"
# LinkedIn retires each version about a year after release; move this on before then.
VERSION = os.getenv("LINKEDIN_API_VERSION") or "202611"
SCOPES = os.getenv("LINKEDIN_PAGE_SCOPES") or (
    "w_organization_social r_organization_social rw_organization_admin w_organization_social_feed r_organization_social_feed")
POSTING_ROLES = ("ADMINISTRATOR", "CONTENT_ADMINISTRATOR", "CONTENT_ADMIN")
MAX_PAGES = 200
TEXT_LIMIT = 3000


def is_page(account) -> bool:
    extra = account.extra if isinstance(getattr(account, "extra", None), dict) else {}
    return extra.get("authorType") == "organization" or bool(extra.get("orgId"))


def headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Linkedin-Version": VERSION, "X-Restli-Protocol-Version": "2.0.0"}


def _org_id(row: Dict[str, Any]) -> str:
    m = re.fullmatch(r"urn:li:organization(?:Brand)?:(\d+)", str(row.get("organization") or row.get("organizationTarget") or ""))
    return m.group(1) if m else ""


async def _names(client: httpx.AsyncClient, token: str, ids: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for i in range(0, len(ids), 50):
        res = await client.get(f"{REST}/organizationsLookup?ids=List({','.join(ids[i:i + 50])})", headers=headers(token))
        if res.status_code == 200:
            for k, v in ((res.json() or {}).get("results") or {}).items():
                out[str(k)] = str((v or {}).get("localizedName") or "")
    for org in [i for i in ids if not out.get(i)][:50]:  # LinkedIn's trial access refuses the batch call
        out[org] = await _name(client, token, org)
    return out


async def _name(client: httpx.AsyncClient, token: str, org: str) -> str:
    res = await client.get(f"{REST}/organizations/{org}", headers=headers(token))
    return str((res.json() or {}).get("localizedName") or "") if res.status_code == 200 else ""


async def list_pages(token: str) -> Tuple[List[Dict[str, str]], str]:
    """([{id, name}], why not) for every page this person may post to."""
    ids: List[str] = []
    async with httpx.AsyncClient(timeout=25.0) as client:
        for start in range(0, MAX_PAGES, 100):
            res = await client.get(f"{REST}/organizationAcls", headers=headers(token),
                                   params={"q": "roleAssignee", "state": "APPROVED", "count": 100, "start": start})
            if res.status_code != 200:
                return [], f"LinkedIn would not list the company pages ({res.status_code}): {res.text[:200]}"
            rows = (res.json() or {}).get("elements") or []
            for r in rows:
                org = _org_id(r)
                if org and org not in ids and r.get("role") in POSTING_ROLES and r.get("state", "APPROVED") == "APPROVED":
                    ids.append(org)
            if len(rows) < 100:
                break
        if not ids:
            return [], "This LinkedIn login does not manage any company page. Ask a page's super admin to add you as a super admin or content admin, then try again."
        names = await _names(client, token, ids)
    return sorted(({"id": i, "name": names.get(i) or f"Page {i}"} for i in ids), key=lambda p: p["name"].lower()), ""


async def test_page(account, token: str) -> Dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.get(f"{REST}/organizations/{account.account_id}", headers=headers(token))
    except httpx.HTTPError:
        return {"ok": True, "handle": account.handle, "accountId": account.account_id}
    if res.status_code == 401:
        return {"ok": False, "error": f"LinkedIn 401: {res.text[:200]}"}
    # Content admins may post but not read the page (403), and a busy LinkedIn says nothing about the login.
    name = (res.json() or {}).get("localizedName") if res.status_code == 200 else ""
    return {"ok": True, "handle": name or account.handle, "accountId": account.account_id}


_RESERVED = re.compile(r"[\\|{}@\[\]()<>#*_~]")
_HASHTAG = re.compile(r"(?<![\w/&#])#(\w+)")


def commentary(text: str) -> str:
    """LinkedIn cuts a page post at an unescaped reserved character, so all are escaped; hashtags stay hashtags."""
    out, at = [], 0
    esc = lambda s: _RESERVED.sub(lambda m: "\\" + m.group(0), s)  # noqa: E731
    for m in _HASHTAG.finditer(text):
        out += [esc(text[at:m.start()]), "{hashtag|\\#|" + esc(m.group(1)) + "}"]
        at = m.end()
    return "".join(out) + esc(text[at:])


def _fail(error: str) -> Dict[str, Any]:
    return {"ok": False, "platform": "linkedin", "error": error}


async def _wait(client: httpx.AsyncClient, token: str, kind: str, urn: str, tries: int) -> str:
    for _ in range(tries):
        res = await client.get(f"{REST}/{kind}/{quote(urn, safe='')}", headers=headers(token))
        status = str((res.json() or {}).get("status") or "") if res.status_code == 200 else ""
        if status == "AVAILABLE":
            return ""
        if status == "PROCESSING_FAILED":
            return "LinkedIn could not process the " + ("video. Check its format (MP4, H.264)." if kind == "videos" else "picture. Use a JPG, PNG or GIF.")
        await asyncio.sleep(3)
    return ""  # still processing: post anyway, LinkedIn shows it once ready


async def _upload_image(client: httpx.AsyncClient, token: str, author: str, raw: bytes) -> Tuple[str, str]:
    reg = await client.post(f"{REST}/images?action=initializeUpload", headers=headers(token), json={"initializeUploadRequest": {"owner": author}})
    if reg.status_code != 200:
        return "", f"{reg.status_code}: LinkedIn did not accept the picture. {reg.text[:200]}"
    value = reg.json()["value"]
    put = await client.put(value["uploadUrl"], content=raw, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream"})
    if put.status_code not in (200, 201, 204):
        return "", f"{put.status_code}: LinkedIn did not accept the picture."
    return value["image"], await _wait(client, token, "images", value["image"], 5)


async def _upload_video(client: httpx.AsyncClient, token: str, author: str, raw: bytes) -> Tuple[str, str]:
    reg = await client.post(f"{REST}/videos?action=initializeUpload", headers=headers(token), json={"initializeUploadRequest": {
        "owner": author, "fileSizeBytes": len(raw), "uploadCaptions": False, "uploadThumbnail": False}})
    if reg.status_code != 200:
        return "", f"{reg.status_code}: LinkedIn did not accept the video. {reg.text[:200]}"
    value = reg.json()["value"]
    parts = []
    for part in value["uploadInstructions"]:
        put = await client.put(part["uploadUrl"], content=raw[part["firstByte"]:part["lastByte"] + 1], headers={"Content-Type": "application/octet-stream"})
        if put.status_code not in (200, 201, 204):
            return "", f"{put.status_code}: LinkedIn did not accept the video."
        parts.append((put.headers.get("etag") or "").strip('"'))
    done = await client.post(f"{REST}/videos?action=finalizeUpload", headers=headers(token), json={"finalizeUploadRequest": {
        "video": value["video"], "uploadToken": value.get("uploadToken") or "", "uploadedPartIds": parts}})
    if done.status_code != 200:
        return "", f"{done.status_code}: LinkedIn did not accept the video. {done.text[:200]}"
    return value["video"], await _wait(client, token, "videos", value["video"], 40)


async def publish(author: str, token: str, text: str, items: List[Dict[str, Any]], max_images: int) -> Dict[str, Any]:
    from app.services.social_publisher import media_bytes

    video = next((m for m in items if m["kind"] == "video"), None)
    content: Optional[Dict[str, Any]] = None
    async with httpx.AsyncClient(timeout=300.0 if video else 60.0) as client:
        media = []
        for m in ([video] if video else items[:max_images]):
            raw, _ = await media_bytes(m["url"], m["kind"])
            if not raw:
                return _fail(f"The {m['kind']} could not be read. Try again later.")
            urn, why = await (_upload_video if video else _upload_image)(client, token, author, raw)
            if why:
                return _fail(why)
            media.append({"id": urn, **({"altText": m["alt"][:4000]} if m.get("alt") and not video else {})})
        if len(media) == 1:
            content = {"media": media[0]}
        elif media:
            content = {"multiImage": {"images": media}}
        body = {
            "author": author, "commentary": commentary(text[:TEXT_LIMIT]), "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False, **({"content": content} if content else {}),
        }
        res = await client.post(f"{REST}/posts", headers=headers(token), json=body)
    if res.status_code != 201:
        return _fail(f"{res.status_code}: {res.text[:300]}")
    post_id = res.headers.get("x-restli-id") or ""
    return {"ok": True, "platform": "linkedin", "id": post_id, "url": f"https://www.linkedin.com/feed/update/{post_id}" if post_id else ""}
