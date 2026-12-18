"""Where the licensed business data sends a person's phone number it was asked for (LinkedInPeople.find_phone). The signed token in the
address names the organisation and the person, so nothing in the body is trusted to say who it is for."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(tags=["Leads"])


@router.post("/hooks/person-phone/{token}")
async def person_phone(token: str, request: Request):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.public_api import links
    from app.services import linkedin_people as LP

    claim = links.read_token(token, LP.PHONE_KIND)
    if not claim:
        raise HTTPException(status_code=404, detail="Not found.")
    try:
        payload = await request.json()
    except ValueError:
        payload = {}
    with org_scope(claim["o"]):
        async with AsyncSessionLocal() as db:
            kept = await LP.take_phone(db, claim["i"], claim["o"], payload if isinstance(payload, dict) else {})
    return {"ok": True, "kept": kept}
