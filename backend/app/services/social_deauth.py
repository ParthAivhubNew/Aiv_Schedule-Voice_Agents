"""Meta's uninstall and data-deletion callbacks: a person removed our app, or asked for their data to go."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
from typing import Any, Dict, List, Optional

from sqlalchemy import delete
from sqlalchemy.future import select

logger = logging.getLogger("social_deauth")

# Which stored id Meta's user_id matches, per network. Threads stores the Threads user id as account_id.
MATCH = {"threads": "account_id"}


def _b64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def parse_signed_request(signed: str, app_secret: str) -> Optional[Dict[str, Any]]:
    """The payload Meta signed with our app secret, or None when the signature does not match."""
    if not signed or not app_secret or "." not in signed:
        return None
    sig_part, payload_part = signed.split(".", 1)
    try:
        sig = _b64(sig_part)
        payload = json.loads(_b64(payload_part))
    except Exception:
        return None
    if not isinstance(payload, dict) or str(payload.get("algorithm") or "").upper() != "HMAC-SHA256":
        return None
    expected = hmac.new(app_secret.encode("utf-8"), payload_part.encode("ascii"), hashlib.sha256).digest()
    return payload if hmac.compare_digest(sig, expected) else None


async def _matching_accounts(s, platform: str, user_id: str) -> List[Any]:
    from app.models.models import SocialAccount

    rows = (await s.execute(select(SocialAccount).where(SocialAccount.platform == platform,
                                                        SocialAccount.account_id == user_id))).scalars().all()
    return list(rows)


async def handle(platform: str, signed: str, app_secret: str, erase: bool) -> Optional[Dict[str, Any]]:
    """Disconnect (uninstall) or delete (erase) every account of this person on this network, in every
    organisation. None when the request is not signed by us."""
    from app.core.tenancy import system_scope
    from app.database import AsyncSessionLocal
    from app.models.models import SocialAccountStat, SocialPostMetric

    payload = parse_signed_request(signed, app_secret)
    if payload is None:
        return None
    user_id = str(payload.get("user_id") or "").strip()
    count = 0
    if user_id and platform in MATCH:
        with system_scope():
            async with AsyncSessionLocal() as s:
                accounts = await _matching_accounts(s, platform, user_id)
                ids = [a.id for a in accounts]
                for acc in accounts:
                    if erase:
                        await s.delete(acc)
                    else:
                        acc.access_token = ""
                        acc.refresh_token = ""
                        acc.token_secret = ""
                        acc.status = "disconnected"
                        acc.last_error = "Access was removed in the network's own settings. Connect again to post."
                if erase and ids:
                    await s.execute(delete(SocialAccountStat).where(SocialAccountStat.account_id.in_(ids)))
                    await s.execute(delete(SocialPostMetric).where(SocialPostMetric.account_id.in_(ids)))
                await s.commit()
                count = len(ids)
    logger.info("%s %s callback: %d account(s)", platform, "delete" if erase else "uninstall", count)
    return {"accounts": count, "code": secrets.token_hex(8)}


def deletion_status_html(code: str) -> str:
    safe = "".join(ch for ch in (code or "") if ch.isalnum())[:32]
    return f"""<!doctype html>
<html><head><title>Data deletion request</title><meta charset="utf-8"><style>body{{font-family:sans-serif;max-width:640px;margin:40px auto;line-height:1.6;padding:0 20px;color:#222;}}</style></head>
<body>
  <h1>Data deletion request</h1>
  <p>Request <strong>{safe or "unknown"}</strong> is complete. The connected account, its access tokens and its post results were deleted from Outreach by Aivhub.</p>
  <p>Questions: support@aivhub.com</p>
</body></html>"""
