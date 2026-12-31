"""The range read behind "Meetings & availability": the same items as the day view, plus what the warnings need."""
from datetime import datetime

import httpx
import pytest

from tests.conftest import make_user
from tests.test_agenda import DAY, _seed

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("funded_house_org")]
RANGE = "/api/together/calendar?start=2026-11-01&end=2026-11-07"


def _by_id(res):
    return {i["id"]: i for i in res["items"]}


async def test_the_range_holds_the_same_things_as_the_day(client, db):
    await _seed(db)
    res = (await client.get(RANGE)).json()
    day = (await client.get(f"/api/together/agenda?date={DAY}&focus=leads")).json()
    here = sorted((i["kind"], i["time"]) for i in res["items"] if i["date"] == DAY)
    assert here == sorted((i["kind"], i["time"]) for g in day["groups"] for i in g["items"])
    assert res["apps"] == ["voice", "leads", "social"] and res["timezone"] == "Europe/London"
    assert _by_id(res)["m1"]["app"] == "meeting" and _by_id(res)["m_other"]["date"] == "2026-11-04"


async def test_meetings_in_any_stored_form_are_found_and_cancelled_ones_are_not(client, db):
    from app.models.models import EmailCampaign, EmailEnrollment, LeadAccount, Meeting, ScheduleItem

    db.add(LeadAccount(id="co1", name="Kestrel Interiors"))
    db.add(LeadAccount(id="co2", name="Someone else"))
    db.add(Meeting(id="a", prospect="Aisha", mission="x", date="Tuesday, 03 Nov 2026", time="2:30 PM", duration="45 min", status="upcoming", lead_id="co1"))
    db.add(Meeting(id="b", prospect="Gone", mission="x", date=DAY, time="10:00", status="cancelled"))
    db.add(ScheduleItem(id="s_b", day=DAY, time="10:00", prospect="Gone", mission="x", kind="video", status="queued", meeting_id="b"))
    db.add(EmailCampaign(id="c9", name="Autumn", status="running"))
    await db.flush()
    for i, lead in enumerate(("co1", "co2")):
        db.add(EmailEnrollment(id=f"e9{i}", campaign_id="c9", email=f"q{i}@x.test", status="active", lead_id=lead, next_action_at=datetime(2026, 11, 3, 9, 0)))
    await db.commit()
    res = _by_id((await client.get(RANGE)).json())
    assert (res["a"]["date"], res["a"]["time"], res["a"]["minutes"], res["a"]["detail"]) == (DAY, "14:30", 45, "Kestrel Interiors")
    assert "b" not in res and "s_b" not in res
    assert res["c9"]["title"] == "2 emails due" and res["c9"]["lead_ids"] == ["co1"]


async def test_other_people_see_only_their_own_meetings_and_unnamed_busy_times(client, db):
    from app.models.models import Meeting

    me, token = await make_user(db, "span_me")
    other, _ = await make_user(db, "span_other")
    for mid, owner, time in (("mine", me.id, "09:00"), ("theirs", other.id, "10:00"), ("company", None, "11:00")):
        db.add(Meeting(id=mid, prospect=f"P {mid}", mission="x", date=DAY, time=time, status="upcoming", owner_id=owner))
    await db.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=__import__("app.main", fromlist=["app"]).app), base_url="http://test",
                                 headers={"Authorization": f"Bearer {token}"}) as c:
        res = (await c.get(RANGE)).json()
    assert [i["id"] for i in res["items"]] == ["mine"] and res["items"][0]["owner"] == "Span_Me" and res["me"] == me.id
    assert res["busy"] == [{"date": DAY, "time": "11:00", "minutes": 15}]
    full = (await client.get(RANGE)).json()
    assert [i["id"] for i in full["items"]] == ["mine", "theirs", "company"] and full["busy"] == []


async def test_bad_ranges_are_refused(client, anon):
    for q in ("start=2026-11-01&end=nope", "start=2026-11-07&end=2026-11-01", "start=2026-01-01&end=2026-12-31", ""):
        assert (await client.get(f"/api/together/calendar?{q}")).status_code == 400
    assert (await anon.get(RANGE)).status_code == 401


async def test_the_meeting_length_changes_what_is_booked(client, db):
    assert (await client.post("/api/calcom/settings", json={"meeting_length": 20})).status_code == 400
    assert (await client.post("/api/calcom/settings", json={"meeting_length": 45})).status_code == 200
    assert (await client.get("/api/calcom/settings")).json()["meeting_length"] == 45
    kinds = {t["slug"]: t for t in (await client.get("/api/calcom/event-types")).json()}
    assert kinds["15-min-discovery"]["length"] == 45 and kinds["15-min-discovery"]["title"] == "45 Min Discovery Call"
    assert (await client.get(RANGE)).json()["length"] == 45

    from app.models.models import LeadAccount, Meeting

    await client.post("/api/calcom/settings", json={"default_event_type_slug": "30-min-deep-dive"})
    db.add(LeadAccount(id="bk", name="Hale Dental", email="gwen@hale.test"))
    await db.commit()
    day = _next_weekday()
    res = await client.post("/api/meetings/from-lead", json={"lead_id": "bk", "date": day, "time": "10:00"})
    assert res.status_code == 200, res.text
    assert (await db.get(Meeting, res.json()["bookingId"])).duration == "45 min"
    assert (await client.get(f"/api/together/calendar?start={day}&end={day}")).json()["length"] == 45


def _next_weekday():
    from datetime import date, timedelta

    day = date.today() + timedelta(days=7)
    while day.weekday() > 3:
        day += timedelta(days=1)
    return day.isoformat()


async def test_an_ordinary_user_without_voice_can_use_every_button(client, db, monkeypatch):
    from app.models.models import LeadAccount, Meeting

    async def availability(_db, _org):
        return {"plugins": {"voice": False, "leads": True, "social": False}, "links": {}}

    monkeypatch.setattr("app.services.connections.availability", availability)
    me, token = await make_user(db, "span_adviser")
    db.add(LeadAccount(id="ord", name="Reyes Motors", email="paul@reyes.test"))
    db.add(Meeting(id="old", prospect="Paul", mission="x", date="2026-11-03", time="09:00", status="upcoming", owner_id=me.id))
    await db.commit()
    day = _next_weekday()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=__import__("app.main", fromlist=["app"]).app), base_url="http://test",
                                 headers={"Authorization": f"Bearer {token}"}) as c:
        assert (await c.get(f"/api/calcom/day?date={day}")).status_code == 200
        booked = await c.post("/api/meetings/from-lead", json={"lead_id": "ord", "date": day, "time": "10:00"})
        assert booked.status_code == 200, booked.text
        res = (await c.get(f"/api/together/calendar?start={day}&end={day}")).json()
        assert [(i["kind"], i["owner_id"], i["detail"], i["how"]) for i in res["items"]] == [("meeting", me.id, "Reyes Motors", "by_hand")] and res["apps"] == ["leads"]
        assert (await c.post(f"/api/calcom/bookings/{booked.json()['bookingId']}/cancel", json={"reason": "x"})).status_code == 200
        assert (await c.post("/api/meetings/old/outcome", json={"status": "completed", "outcome": "Attended"})).status_code == 200
        assert (await c.get(f"/api/together/calendar?start={day}&end={day}")).json()["items"] == []
