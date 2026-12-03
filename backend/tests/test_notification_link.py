"""A workflow's notification says which saved company it is about, so the bell's Open button goes to that company in Leads. Before this it carried only
text, and the screen guessed a Voice page from the word "company" (2 Dec 2026)."""
import pytest
from sqlalchemy import select, text

from app.core.tenancy import org_scope
from app.models.models import LeadAccount, Notification
from app.services import workflows as W

ORG = "org_notiflink"
STEP = {"type": "action", "action": "notify", "value": "New company saved: {{company}}", "subject": ""}
RULE = {"id": "wf_t", "name": "Welcome every new company"}


async def world(db):
    await db.execute(text("INSERT INTO organizations (id, name, slug, status) VALUES (:i, :i, :i, 'active') ON CONFLICT DO NOTHING"), {"i": ORG})
    await db.commit()
    with org_scope(ORG):
        db.add(LeadAccount(id="acc_nl", org_id=ORG, name="Acme Ltd"))
        await db.commit()


@pytest.mark.db
async def test_the_notification_names_the_company_and_the_list_returns_the_link(db):
    from app.api.profile import list_notifications

    await world(db)
    with org_scope(ORG):
        lead = await db.get(LeadAccount, "acc_nl")
        assert "send you a notification" in await W.run_action(db, ORG, lead, STEP, RULE, dry=False, event="lead.created", data={})
        await db.commit()
        rows = await list_notifications(db)
    mine = [r for r in rows if r["text"] == "New company saved: Acme Ltd"]
    assert len(mine) == 1
    assert mine[0]["link"] == {"app": "leads", "id": "acc_nl"}


@pytest.mark.db
async def test_a_dry_run_writes_nothing_and_an_event_with_no_company_has_no_link(db):
    await world(db)
    with org_scope(ORG):
        lead = await db.get(LeadAccount, "acc_nl")
        before = len((await db.execute(select(Notification))).scalars().all())
        assert "would send you a notification" in await W.run_action(db, ORG, lead, STEP, RULE, dry=True, event="lead.created", data={})
        await W.run_action(db, ORG, None, {**STEP, "value": "A post went live"}, RULE, dry=False, event="post.published", data={})
        await db.commit()
        rows = (await db.execute(select(Notification).order_by(Notification.created_at.desc()))).scalars().all()
    assert len(rows) == before + 1  # only the real one was written
    assert rows[0].text == "A post went live" and rows[0].link is None
