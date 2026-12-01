"""Lists: named groups of saved companies. Build one in Saved Accounts, enrich it, then run a campaign on it.

A list only holds company ids (the companies themselves stay in Saved Accounts), kept in one small
settings document per organisation.

Lists are private to the person who made them: each person sees and changes only their own, an admin sees and can change all of them.
A list made before this has only the maker's name, which is not enough to tell people apart: it is for admins only until one assigns it (POST /leads/lists/{id}/owner).
A caller with no signed-in person behind it (the system, a key not tied to a user) is not limited.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import current_org
from app.database import get_db
from app.models.models import LeadAccount
from app.services import credits as credit

router = APIRouter(prefix="/leads/lists", tags=["Leads"])

MAX_LISTS = 200
MAX_NAME = 80
MAX_IDS = 5000
CHUNK = 500
VIRTUAL_ID = "lst_unsorted"


class ListIn(BaseModel):
    name: str = ""
    ids: List[str] = Field(default_factory=list, max_length=MAX_IDS)


class ListPatch(BaseModel):
    name: Optional[str] = None
    add: List[str] = Field(default_factory=list, max_length=MAX_IDS)
    remove: List[str] = Field(default_factory=list, max_length=MAX_IDS)


async def _caller(db: AsyncSession) -> Optional[Dict[str, Any]]:
    """Who is asking: {id, name, username, admin}, or None when no person is behind the call (then nothing is hidden)."""
    from app.core.accounts import effective_access
    from app.core.tenancy import current_actor
    from app.models.models import Operator

    actor = current_actor()
    op = await db.get(Operator, actor) if actor else None
    if op is None:
        return None
    is_admin, _, _ = await effective_access(db, op)
    return {"id": op.id, "name": op.name or "", "username": op.username or "", "admin": bool(is_admin)}


def _owned(l: Dict[str, Any], c: Optional[Dict[str, Any]]) -> bool:
    """Made by this person, by id. A list with no recorded maker id belongs to nobody until an admin assigns it: two people can share a display name."""
    if c is None:
        return True
    return bool(l.get("owner_id")) and l["owner_id"] == c["id"]


def _can_see(l: Dict[str, Any], c: Optional[Dict[str, Any]]) -> bool:
    return c is None or c["admin"] or _owned(l, c)


def _stamp(c: Optional[Dict[str, Any]], fallback: str = "") -> Dict[str, Any]:
    now = datetime.utcnow().isoformat() + "Z"
    return {"owner_id": c["id"] if c else "", "owner": (c["name"] or c["username"]) if c else fallback, "created_at": now, "updated_at": now}


def _key() -> str:
    return f"leadlists:{current_org()}"


async def _lock(db: AsyncSession) -> None:
    """Hold this organisation's lists document until the caller commits, so two requests never
    load the same copy and overwrite each other (same pattern as credits._lock)."""
    from app.models.models import AppSetting

    q = select(AppSetting.id).where(AppSetting.id == _key()).with_for_update()
    if (await db.execute(q)).first() is None:
        db.add(AppSetting(id=_key(), data={}))
        await db.flush()
        await db.execute(q)


async def _load(db: AsyncSession) -> List[Dict[str, Any]]:
    return list((await credit._get_doc(db, _key())).get("lists") or [])


async def _save(db: AsyncSession, lists: List[Dict[str, Any]]) -> None:
    await credit._put_doc(db, _key(), {"lists": lists})
    await db.commit()


async def _existing(db: AsyncSession, ids: List[str]) -> List[str]:
    """Only ids that are really saved accounts of this organisation, in the order given, no repeats."""
    if not ids:
        return []
    found: set = set()
    uniq = list(dict.fromkeys(ids))
    for n in range(0, len(uniq), CHUNK):
        found |= set((await db.execute(select(LeadAccount.id).where(LeadAccount.id.in_(uniq[n:n + CHUNK])))).scalars().all())
    seen: List[str] = []
    for i in ids:
        if i in found and i not in seen:
            seen.append(i)
    return seen


async def _clean(db: AsyncSession, lists: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop ids of companies removed since (so counts are always true)."""
    every = [i for l in lists for i in l["ids"]]
    alive = set(await _existing(db, every))
    return [{**l, "ids": [i for i in l["ids"] if i in alive]} for l in lists]


async def _checking() -> set:
    from app.services import company_check_job

    return await company_check_job.locked_ids()


def _name(raw: str) -> str:
    name = " ".join((raw or "").split())[:MAX_NAME]
    if not name:
        raise HTTPException(status_code=400, detail="Give the list a name.")
    return name


async def put_in_list(db: AsyncSession, list_id: str, list_name: str, ids: List[str], owner: str = "") -> Dict[str, Any]:
    """Add companies to a list by id, or by name (an existing list with that name, else a new one).
    Used when saving a search or an imported file straight into a list."""
    await _lock(db)
    lists = await _load(db)
    who = await _caller(db)
    hit = next((l for l in lists if l["id"] == list_id and _can_see(l, who)), None) if list_id else None
    created = False
    if not hit and list_name.strip():
        name = _name(list_name)
        hit = next((l for l in lists if l["name"].lower() == name.lower() and _owned(l, who)), None)  # the person's own list of that name
        if not hit:
            if len(lists) >= MAX_LISTS:
                raise HTTPException(status_code=400, detail=f"You can keep up to {MAX_LISTS} lists. Delete one first.")
            hit = {"id": f"lst_{uuid.uuid4().hex[:10]}", "name": name, "ids": [], **_stamp(who, owner)}
            lists.insert(0, hit)
            created = True
    if not hit:
        raise HTTPException(status_code=404, detail="That list doesn't exist any more.")
    hit["ids"] = await _existing(db, hit["ids"] + ids)
    hit["updated_at"] = datetime.utcnow().isoformat() + "Z"
    await _save(db, lists)
    return {"id": hit["id"], "name": hit["name"], "count": len(hit["ids"]), "created": created}


UNSORTED = "Unsorted"


async def _loose(db: AsyncSession, lists: List[Dict[str, Any]]) -> List[str]:
    """Saved companies that are in no list."""
    placed = {i for l in lists for i in l["ids"]}
    every = (await db.execute(select(LeadAccount.id).order_by(LeadAccount.created_at))).scalars().all()
    return [i for i in every if i not in placed]


async def _with_unsorted(db: AsyncSession, lists: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """"Unsorted" is a view, never stored: the saved companies that are in no list. Taking a company out of
    its last list, or deleting a list, therefore sticks; nothing is written by reading."""
    loose = await _loose(db, lists)
    if not loose:
        return lists
    taken = any(l["name"].lower() == UNSORTED.lower() for l in lists)
    return lists + [{"id": VIRTUAL_ID, "name": "Not in any list" if taken else UNSORTED, "ids": loose, "virtual": True}]


async def _within_areas(db: AsyncSession, lists: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """The lists as this person may see them: companies outside their own areas are left out (and counted). Nothing changes for a person
    with no personal area limit. The stored lists are never altered, only the copy that is returned."""
    from app.services import data_access as DA

    if not (await DA.current_scope(db)).limited:
        return lists, 0
    every = list(dict.fromkeys(i for l in lists for i in l.get("ids", [])))
    kept, _ = await DA.visible_account_ids(db, every)
    keep = set(kept)
    out, dropped = [], 0
    for l in lists:
        shown = [i for i in l.get("ids", []) if i in keep]
        dropped += len(l.get("ids", [])) - len(shown)
        out.append({**l, "ids": shown})
    return out, dropped


async def _without_excluded(db: AsyncSession, lists: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Companies the organisation's exclusion list leaves out are not part of a list for anyone but an admin. Stored lists are never altered."""
    from app.services import org_rules

    every = list(dict.fromkeys(i for l in lists for i in l.get("ids", [])))
    if not every:
        return lists
    recs: Dict[str, str] = {}
    for n in range(0, len(every), CHUNK):
        for aid, rid in (await db.execute(select(LeadAccount.id, LeadAccount.business_record_id).where(LeadAccount.id.in_(every[n:n + CHUNK]), LeadAccount.business_record_id.isnot(None)))).all():
            recs[aid] = rid
    left = await org_rules.excluded_record_ids(db, list(set(recs.values()))) if recs else set()
    if not left:
        return lists
    gone = {a for a, r in recs.items() if r in left}
    return [{**l, "ids": [i for i in l.get("ids", []) if i not in gone]} for l in lists]


@router.get("")
async def all_lists(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    from app.services import data_access as DA

    who = await _caller(db)
    lists = await _clean(db, [l for l in await _load(db) if _can_see(l, who)])
    # "Not in any list" cannot be told apart by person (a saved company has no maker), so only admins and person-less callers get it.
    everyone = who is None or who["admin"]
    # An excluded company is in nobody's list view, an admin's included (the stored lists are not changed).
    shown, dropped = await _within_areas(db, await _without_excluded(db, await _with_unsorted(db, lists) if everyone else lists))
    viewer = {"id": who["id"] if who else "", "name": who["name"] if who else "", "username": who["username"] if who else "", "admin": everyone}
    return {"lists": shown, "viewer": viewer, **({"access_notice": DA.OUTSIDE_NOTICE} if dropped else {})}


@router.post("")
async def create(body: ListIn, request: Request, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    await _lock(db)
    lists = await _load(db)
    if len(lists) >= MAX_LISTS:
        raise HTTPException(status_code=400, detail=f"You can keep up to {MAX_LISTS} lists. Delete one first.")
    name = _name(body.name)
    who = await _caller(db)
    if any(l["name"].lower() == name.lower() and _owned(l, who) for l in lists):
        raise HTTPException(status_code=409, detail=f"You already have a list called {name}.")
    from app.core.auth_middleware import current

    ctx = current(request) or {}
    made = {"id": f"lst_{uuid.uuid4().hex[:10]}", "name": name, "ids": await _existing(db, body.ids), **_stamp(who, ctx.get("name") or ctx.get("username") or "")}
    await _save(db, [made] + lists)
    wanted = list(dict.fromkeys(body.ids))
    return {"list": made, "added": len(made["ids"]), "already": 0, "missing": len(wanted) - len(made["ids"])}


@router.patch("/{list_id}")
async def change(list_id: str, body: ListPatch, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    await _lock(db)
    lists = await _load(db)
    who = await _caller(db)
    hit = next((l for l in lists if l["id"] == list_id and _can_see(l, who)), None)
    if not hit and list_id == VIRTUAL_ID and (who is None or who["admin"]):
        # Renaming or adding to the "not in any list" view makes it a real list holding those companies.
        loose = await _loose(db, lists)
        if loose and (body.name is not None or body.add):
            if len(lists) >= MAX_LISTS:
                raise HTTPException(status_code=400, detail=f"You can keep up to {MAX_LISTS} lists. Delete one first.")
            hit = {"id": f"lst_{uuid.uuid4().hex[:10]}", "name": UNSORTED, "ids": loose, **_stamp(who)}
            lists = [hit] + lists
        elif loose:
            return {"list": {"id": VIRTUAL_ID, "name": UNSORTED, "ids": loose, "virtual": True}, "added": 0, "already": 0, "missing": 0, "already_items": []}
    if not hit:
        raise HTTPException(status_code=404, detail="That list doesn't exist any more.")
    if body.name is not None:
        name = _name(body.name)
        same_maker = lambda l: (l.get("owner_id") or "") == (hit.get("owner_id") or "") and (l.get("owner") or "") == (hit.get("owner") or "")
        if any(l["name"].lower() == name.lower() and l["id"] != list_id and same_maker(l) for l in lists):
            raise HTTPException(status_code=409, detail=f"You already have a list called {name}.")
        hit["name"] = name
    gone = set(body.remove)
    if gone & await _checking():
        raise HTTPException(status_code=409, detail="Some of these companies are being checked right now. Take them out of the list when the check has finished.")
    before = set(hit["ids"]) - gone
    wanted = list(dict.fromkeys(body.add))
    real = set(await _existing(db, wanted))
    hit["ids"] = await _existing(db, [i for i in hit["ids"] if i not in gone] + body.add)
    hit["updated_at"] = datetime.utcnow().isoformat() + "Z"
    await _save(db, lists)
    # What really happened, so the screen never says "added 36" when 11 were already there and 2 are not saved companies.
    already_ids = [i for i in wanted if i in real and i in before]
    shown = already_ids[:300]
    rows = {r.id: r for r in (await db.execute(select(LeadAccount).where(LeadAccount.id.in_(shown)))).scalars().all()} if shown else {}
    already_items = [{"id": i, "name": rows[i].name, "website": rows[i].website or "", "phone": rows[i].phone or "", "email": rows[i].email or "",
                      "contact": rows[i].contact_name or "", "place": rows[i].region or ""} for i in shown if i in rows]
    from app.services import data_access as DA

    shown_list, dropped = await _within_areas(db, [hit])
    hit = shown_list[0]
    return {"list": hit, **({"access_notice": DA.OUTSIDE_NOTICE} if dropped else {}), "added": len([i for i in wanted if i in real and i not in before]),
            "already": len(already_ids), "missing": len([i for i in wanted if i not in real]), "already_items": already_items}


class OwnerIn(BaseModel):
    operator_id: str


@router.post("/{list_id}/owner")
async def assign_owner(list_id: str, body: OwnerIn, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Admins only: hand a list (often an older one with no recorded maker) to a person of this organisation."""
    from app.models.models import Operator

    who = await _caller(db)
    if who is not None and not who["admin"]:
        raise HTTPException(status_code=403, detail="Only an administrator can give a list to someone.")
    person = await db.get(Operator, body.operator_id)
    if person is None:
        raise HTTPException(status_code=404, detail="That person isn't in this organisation.")
    await _lock(db)
    lists = await _load(db)
    hit = next((l for l in lists if l["id"] == list_id), None)
    if not hit:
        raise HTTPException(status_code=404, detail="That list doesn't exist any more.")
    if any(l["id"] != list_id and l["name"].lower() == hit["name"].lower() and l.get("owner_id") == person.id for l in lists):
        raise HTTPException(status_code=409, detail=f"{person.name or person.username} already has a list called {hit['name']}.")
    hit["owner_id"] = person.id
    hit["owner"] = person.name or person.username or ""
    hit["updated_at"] = datetime.utcnow().isoformat() + "Z"
    await _save(db, lists)
    return {"list": hit}


@router.delete("/{list_id}")
async def delete(list_id: str, db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    if list_id == VIRTUAL_ID:
        return {"ok": True}  # a view of companies in no list: there is nothing stored to delete
    await _lock(db)
    lists = await _load(db)
    who = await _caller(db)
    keep = [l for l in lists if not (l["id"] == list_id and _can_see(l, who))]
    if len(keep) == len(lists):
        raise HTTPException(status_code=404, detail="That list doesn't exist any more.")
    mine = next((l for l in lists if l["id"] == list_id), {})
    if set(mine.get("ids") or []) & await _checking():
        raise HTTPException(status_code=409, detail="Companies in this list are being checked right now. Delete the list when the check has finished.")
    await _save(db, keep)
    return {"ok": True}
