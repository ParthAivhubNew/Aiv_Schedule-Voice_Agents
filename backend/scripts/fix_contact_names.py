"""D-24: gives saved contacts their full name back where only the forenames were kept ("Nigel David" -> "Nigel Meeking").

    python scripts/fix_contact_names.py                      # preview: prints every change, writes nothing
    python scripts/fix_contact_names.py --company norsk      # preview one company, with the evidence behind it
    python scripts/fix_contact_names.py --apply              # make the changes; the old values are saved to a file first
    python scripts/fix_contact_names.py --undo data/contact_names_20270104_101500.jsonl

A name is changed only when it is the forenames of exactly one current officer Companies House lists for that company, or when it was
saved surname first. The directors read from Companies House are only read here, never written, so it is safe beside a directors run.
Safe to run again: companies whose directors had not been read yet are picked up the next time.
"""
import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sqlalchemy import select, update  # noqa: E402

from app.core.tenancy import system_scope  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.models.models import BusinessRecord, EmailEnrollment, LeadAccount  # noqa: E402
from app.services import contact_names as CN  # noqa: E402

BATCH = 500
A, B, E = LeadAccount, BusinessRecord, EmailEnrollment


def better_name(name, email, officers):
    """(new name, why), or ("", "") when the saved one stays."""
    if not name or "@" in name:
        return "", ""
    turned = CN.clean(name)
    full = CN.completed(turned, officers, email)
    if full:
        return full, "the only current officer with these forenames"
    return (turned, "was saved surname first") if CN.register_parts(name) and turned != name else ("", "")


def better_research(research, officers):
    fixed = CN.with_full_names(research, officers)
    return fixed if fixed != research else None


async def rows_after(db, last, company):
    q = select(A.id, A.org_id, A.name, A.contact_name, A.contact_forenames, A.contact_surname, A.email, A.source, A.research, A.business_record_id,
               B.officers, B.people_checked_at).outerjoin(B, B.id == A.business_record_id).where(A.id > last)
    if company:
        q = q.where(A.name.ilike(f"%{company}%"))
    return (await db.execute(q.order_by(A.id).limit(BATCH))).all()


async def fix_enrollments(db, row, new, saved, apply):
    """People already in an email campaign carry their own copy of the name."""
    parts, n = CN.merge_names(new), 0
    old = " ".join(row.contact_name.split()).lower()
    for e in (await db.execute(select(E.id, E.first_name, E.last_name).where(E.lead_id == row.id, E.status.in_(("active", "paused"))))).all():
        if f"{e.first_name or ''} {e.last_name or ''}".strip().lower() != old:
            continue
        n += 1
        if apply:
            saved.append({"table": "email_enrollments", "id": e.id, "old": {"first_name": e.first_name, "last_name": e.last_name}, "new": parts})
            await db.execute(update(E).where(E.id == e.id).values(**parts))
    return n


async def run(apply, company, path):
    last, started = "", time.time()
    seen = names = research = campaigns = unread = changed_since = check = 0
    out = None
    while True:
        async with AsyncSessionLocal() as db:
            rows = await rows_after(db, last, company)
            if not rows:
                break
            saved = []
            for r in rows:
                new, why = better_name(r.contact_name, r.email, r.officers)
                left = CN.check(new or r.contact_name, r.email, r.officers, r.name)
                check += bool(left)
                if r.contact_name and r.business_record_id and not r.officers and r.people_checked_at is None:
                    unread += 1
                fixed = better_research(r.research, r.officers)
                values = {}
                if new:
                    print(f'{r.org_id}  {r.name}: "{r.contact_name}" -> "{new}"  ({why})')
                    values["contact_name"] = new
                    names += 1
                    campaigns += await fix_enrollments(db, r, new, saved, apply)
                if fixed is not None:
                    values["research"] = fixed
                    research += 1
                if company:
                    people = [p.get("name") for p in (r.research or {}).get("people") or [] if isinstance(p, dict)] if isinstance(r.research, dict) else []
                    print(f"  {r.name} [{r.id}]: saved as {r.contact_name!r}, source {r.source}, email {r.email or 'none'}, research people {people}")
                    print(f"    officers: {[o.get('name') for o in r.officers or [] if isinstance(o, dict)] or ('none' if r.people_checked_at else 'not read yet')}")
                    print(f"    after this: {left['text'] if left else 'nothing left to check'}")
                fores, surname = CN.split(new or r.contact_name)
                if new or (r.contact_forenames or "", r.contact_surname or "") != (fores, surname):
                    values.update(contact_forenames=fores, contact_surname=surname)
                if apply and values:
                    done = await db.execute(update(A).where(A.id == r.id, A.contact_name.is_not_distinct_from(r.contact_name)).values(updated_at=A.updated_at, **values))
                    if not done.rowcount:
                        changed_since += 1
                        continue
                    if new or fixed is not None:
                        saved.append({"table": "lead_accounts", "id": r.id, "new": {k: values[k] for k in ("contact_name", "research") if k in values},
                                      "old": {k: getattr(r, k) for k in ("contact_name", "research") if k in values}})
            if apply:
                if saved:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    out = out or open(path, "a", encoding="utf-8")
                    out.writelines(json.dumps(s) + "\n" for s in saved)
                    out.flush()
                await db.commit()
        last, seen = rows[-1].id, seen + len(rows)
    if out:
        out.close()
    print(f"\n{'Changed' if apply else 'Preview only, nothing was written'}: {seen:,} saved companies read in {time.time() - started:.0f}s.")
    print(f"  {names:,} contact names {'corrected' if apply else 'to correct'}, {campaigns:,} of those people also in a running campaign, {research:,} research results.")
    print(f"  {check:,} contacts will show \"Check name\" (the name and email disagree, or there is no surname).")
    print(f"  {unread:,} contacts belong to companies whose directors are not read yet: run this again once the directors run has reached them.")
    if changed_since:
        print(f"  {changed_since:,} were edited by someone while this ran and were left alone.")
    if out:
        print(f"  The old values are in {path}. To put them back: python scripts/fix_contact_names.py --undo {path}")
    if not seen:
        print("  No saved companies were found." + (f' None has "{company}" in its name.' if company else " Check that this is the right database."))


async def undo(path):
    back = skipped = 0
    models = {"lead_accounts": A, "email_enrollments": E}
    with open(path, encoding="utf-8") as f:
        entries = [json.loads(line) for line in f if line.strip()]
    async with AsyncSessionLocal() as db:
        for s in reversed(entries):
            model, old = models[s["table"]], dict(s["old"])
            key = "contact_name" if model is A else "last_name"
            q = update(model).where(model.id == s["id"])
            if key in s["new"]:
                q = q.where(getattr(model, key) == s["new"][key])  # somebody has edited it since: theirs stays
            if "contact_name" in old:
                old["contact_forenames"], old["contact_surname"] = CN.split(old["contact_name"])
            done = await db.execute(q.values(**old))
            back, skipped = back + done.rowcount, skipped + (0 if done.rowcount else 1)
        await db.commit()
    print(f"Put back {back:,} rows. {skipped:,} had been edited since, or are gone, and were left alone.")


async def main(args):
    with system_scope():
        if args.undo:
            await undo(args.undo)
        else:
            await run(args.apply, args.company, os.path.join(ROOT, "data", f"contact_names_{datetime.utcnow():%Y%m%d_%H%M%S}.jsonl"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--company", default="")
    ap.add_argument("--undo", default="")
    asyncio.run(main(ap.parse_args()))
