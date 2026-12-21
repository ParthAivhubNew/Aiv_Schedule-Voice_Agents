"""Telegram channels: one platform bot, added as an admin to each customer's channel, posts for them."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import settings

logger = logging.getLogger("social_telegram")

API = "https://api.telegram.org"
TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024
UPLOAD_LIMIT = 50 * 1024 * 1024
PHOTO_LIMIT = 10 * 1024 * 1024
POSTABLE_TYPES = ("channel", "supergroup", "group")


class TelegramError(Exception):
    pass


def hide_token(text: str, token: str) -> str:
    out = str(text or "")
    if token:
        out = out.replace(token, "[hidden]")
    return re.sub(r"bot\d+:[A-Za-z0-9_-]{20,}", "bot[hidden]", out)


async def call(token: str, method: str, data: Optional[Dict[str, Any]] = None,
               files: Optional[Dict[str, Tuple[str, bytes, str]]] = None, timeout: float = 60.0) -> Any:
    """One Bot API call. Errors read 'Telegram <code>: <description>' and never contain the token."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.post(f"{API}/bot{token}/{method}", data=data or {}, files=files or None)
    except httpx.HTTPError as e:
        raise TelegramError(hide_token(f"Telegram could not be reached ({type(e).__name__}). Try again later.", token)) from None
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code == 200 and body.get("ok"):
        return body.get("result")
    code = body.get("error_code") or res.status_code
    raise TelegramError(hide_token(f"Telegram {code}: {body.get('description') or res.text[:200]}", token))


def channel_ref(raw: str) -> str:
    """@username or a numeric chat id from what the person typed (a name, @name, t.me link or -100… id)."""
    s = (raw or "").strip()
    s = re.sub(r"^(https?://)?(www\.)?(t|telegram)\.me/", "", s, flags=re.I).split("?")[0].strip("/")
    if re.fullmatch(r"-?\d{5,20}", s):
        return s
    s = s.lstrip("@")
    return f"@{s}" if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,31}", s) else ""


def connect_code(org_id: str) -> str:
    """The code a person puts in the channel description to prove it is theirs (same for one organisation)."""
    digest = hmac.new((settings.SECRET_KEY or "").encode("utf-8"), f"telegram:{org_id}".encode("utf-8"), hashlib.sha256)
    return "OUTREACH-" + digest.hexdigest()[:8].upper()


def permalink(chat: Dict[str, Any], message_id: Any) -> str:
    if not message_id:
        return ""
    if chat.get("username"):
        return f"https://t.me/{chat['username']}/{message_id}"
    cid = str(chat.get("id") or "")
    return f"https://t.me/c/{cid[4:]}/{message_id}" if cid.startswith("-100") else ""


async def verify_channel(token: str, raw: str, code: str) -> Dict[str, Any]:
    """Check the bot is an admin that can post there and the description holds this organisation's code."""
    ref = channel_ref(raw)
    if not ref:
        return {"ok": False, "error": "Type the channel's @username, its t.me link, or its numeric ID."}
    try:
        me = await call(token, "getMe")
    except TelegramError as e:
        return {"ok": False, "error": str(e)}
    try:
        chat = await call(token, "getChat", {"chat_id": ref})
    except TelegramError as e:
        if "chat not found" in str(e).lower():
            return {"ok": False, "error": f"Telegram can't find {ref}. Add @{me.get('username')} to the channel as an admin first, then try again."}
        return {"ok": False, "error": str(e)}
    if chat.get("type") not in POSTABLE_TYPES:
        return {"ok": False, "error": "That is not a channel or group."}
    if code not in str(chat.get("description") or ""):
        return {"ok": False, "error": f"Put {code} in the channel description, save it, then click Verify again. You can remove it afterwards."}
    try:
        member = await call(token, "getChatMember", {"chat_id": chat["id"], "user_id": me["id"]})
    except TelegramError as e:
        return {"ok": False, "error": str(e)}
    status = member.get("status")
    if status not in ("administrator", "creator"):
        return {"ok": False, "error": f"@{me.get('username')} is not an admin of this channel. Make it an admin with permission to post."}
    if chat.get("type") == "channel" and not member.get("can_post_messages"):
        return {"ok": False, "error": f"@{me.get('username')} is an admin but can't post. Turn on \"Post messages\" for it."}
    return {"ok": True, "chat": chat, "bot": me}


def account_fields(chat: Dict[str, Any], bot: Dict[str, Any]) -> Dict[str, Any]:
    title = chat.get("title") or chat.get("username") or str(chat.get("id"))
    handle = f"@{chat['username']}" if chat.get("username") else title
    return {
        "account_id": str(chat["id"]),
        "handle": handle,
        "label": f"Telegram · {handle}",
        "extra": {"chatType": chat.get("type") or "", "title": title, "username": chat.get("username") or "",
                  "botUsername": bot.get("username") or ""},
    }


def _chat_of(account) -> Dict[str, Any]:
    extra = account.extra if isinstance(account.extra, dict) else {}
    return {"id": (account.account_id or "").strip(), "username": extra.get("username") or ""}


async def test(account, token: str) -> Dict[str, Any]:
    chat_id = (account.account_id or "").strip()
    try:
        me = await call(token, "getMe")
        chat = await call(token, "getChat", {"chat_id": chat_id})
        member = await call(token, "getChatMember", {"chat_id": chat_id, "user_id": me["id"]})
    except TelegramError as e:
        return {"ok": False, "error": str(e)}
    if member.get("status") not in ("administrator", "creator"):
        return {"ok": False, "error": f"Telegram 403: @{me.get('username')} is no longer an admin of this channel. Add it back, then reconnect."}
    handle = f"@{chat['username']}" if chat.get("username") else (chat.get("title") or chat_id)
    return {"ok": True, "handle": handle, "accountId": str(chat.get("id") or chat_id)}


async def followers(account, token: str) -> Optional[int]:
    try:
        n = await call(token, "getChatMemberCount", {"chat_id": (account.account_id or "").strip()})
    except TelegramError:
        return None
    return n if isinstance(n, int) else None


async def _files(items: List[Dict[str, Any]]) -> List[Tuple[str, bytes, str]]:
    from app.services.social_publisher import media_bytes

    out = []
    for i, m in enumerate(items):
        raw, mime = await media_bytes(m["url"], m["kind"])
        if not raw:
            raise TelegramError("Telegram 400: a picture or video in this post could not be read.")
        limit = PHOTO_LIMIT if m["kind"] == "image" else UPLOAD_LIMIT
        if len(raw) > limit:
            raise TelegramError(f"Telegram 400: a {'picture' if m['kind'] == 'image' else 'video'} is "
                                f"{len(raw) // (1024 * 1024)} MB; Telegram takes up to {limit // (1024 * 1024)} MB from apps.")
        ext = "mp4" if m["kind"] == "video" else (mime.split("/")[-1] if "/" in mime else "jpg")
        out.append((f"file{i}.{ext}", raw, mime))
    return out


async def publish(account, token: str, text: str, items: List[Dict[str, Any]],
                  reply_to: Any = None) -> Dict[str, Any]:
    chat = _chat_of(account)
    if not chat["id"]:
        return {"ok": False, "platform": "telegram", "error": "No connected telegram channel. Connect it under Accounts."}
    text = (text or "").strip()
    base: Dict[str, Any] = {"chat_id": chat["id"]}
    if reply_to:
        base["reply_parameters"] = json.dumps({"message_id": int(reply_to)})
    try:
        if not items:
            msg = await call(token, "sendMessage", {**base, "text": text[:TEXT_LIMIT]})
            mid = msg.get("message_id")
        else:
            files = await _files(items)
            caption = text if len(text) <= CAPTION_LIMIT else ""
            if len(items) == 1:
                kind = items[0]["kind"]
                field, method = ("video", "sendVideo") if kind == "video" else ("photo", "sendPhoto")
                data = {**base, "caption": caption}
                if kind == "video":
                    data["supports_streaming"] = "true"
                msg = await call(token, method, data, files={field: files[0]}, timeout=300.0)
                mid = msg.get("message_id")
            else:
                media = [{"type": "video" if m["kind"] == "video" else "photo", "media": f"attach://f{i}"}
                         for i, m in enumerate(items)]
                if caption:
                    media[0]["caption"] = caption
                msgs = await call(token, "sendMediaGroup", {**base, "media": json.dumps(media)},
                                  files={f"f{i}": f for i, f in enumerate(files)}, timeout=300.0)
                mid = (msgs or [{}])[0].get("message_id")
    except TelegramError as e:
        return {"ok": False, "platform": "telegram", "error": str(e)}
    res = {"ok": True, "platform": "telegram", "id": str(mid or ""), "url": permalink(chat, mid)}
    if items and text and not caption:
        # The pictures are live, so a refused text reply is reported, never a failed post (a retry would post them twice).
        data = {"chat_id": chat["id"], "text": text[:TEXT_LIMIT]}
        if str(mid or "").isdigit():
            data["reply_parameters"] = json.dumps({"message_id": int(mid)})
        try:
            await call(token, "sendMessage", data)
            res["textReply"] = {"ok": True}
        except TelegramError as e:
            res["textReply"] = {"ok": False, "error": str(e)}
    return res
