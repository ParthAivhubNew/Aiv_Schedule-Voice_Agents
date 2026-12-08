"""The Today list: ten businesses per advisor each morning, scored on fit, why now, reachability and recency, never the same business for two
advisors, and a report of how many were contacted."""
from datetime import date, datetime, timedelta

import pytest

from app.core.tenancy import org_scope
from app.models.models import OperatorDataScope, PhoneScreening
from app.services import today_list as TL
from tests.test_territory import ORG, client, fresh, rec, world  # noqa: F401

TODAY = date(2026, 12, 8)


def facts(**kw):
    return {"id": "b1", "name": "Alpha Ltd", "kind": "company", "label": "Private limited company", "corporate": True, "postcode": "BN1 1AA", "district": "BN1",
            "region": "Brighton", "address": True, "phone": "01273 100001", "email": "info@alpha.co.uk", "google_phone": False, "fit_raw": 60.0,
            "incorporated_on": None, "new_director_on": "", **kw}


def overlay(**kw):
    return {"dnc": set(), "tps": {"status": "clear", "ctps": False, "fresh": True, "checked_at": None}, "email_blocked": False, "given_email": "",
            "permissions": {}, "history": [], "last": None, "status": {"code": "new", "label": "New"}, "follow_ups": {}, "recent": {}, "flagged_by": set(),
            "kinds": set(), "interested": False, **kw}


def test_fresh_news_and_reach_raise_the_score_and_a_recent_contact_removes_it():
    base = TL.score(facts(), overlay(), "a1", TODAY)
    assert base["score"] == pytest.approx(0.6 * 1.15)  # fit 0.6, callable and emailable
    director = TL.score(facts(new_director_on="2026-11-20"), overlay(), "a1", TODAY)
    assert director["tags"] == ["New director"] and director["score"] > base["score"]
    newco = TL.score(facts(incorporated_on=TODAY - timedelta(days=60)), overlay(), "a1", TODAY)
    assert newco["tags"] == ["New company"] and base["score"] < newco["score"] < director["score"]
    assert TL.score(facts(), overlay(last={"at": "2026-12-01T10:00:00Z"}), "a1", TODAY) is None  # contacted a week ago: not picked
    older = TL.score(facts(), overlay(last={"at": "2026-11-15T10:00:00Z"}), "a1", TODAY)
    assert older["score"] < base["score"] and TL.score(facts(), overlay(last={"at": "2026-09-01T10:00:00Z"}), "a1", TODAY)["score"] < base["score"]


def test_a_business_that_cannot_be_called_or_emailed_or_asked_not_to_be_contacted_is_never_picked():
    assert TL.score(facts(phone="", email=""), overlay(), "a1", TODAY) is None  # visit or post only
    assert TL.score(facts(), overlay(dnc={"call", "email", "visit", "post"}), "a1", TODAY) is None
    assert TL.score(facts(), overlay(status={"code": "joined", "label": "Joined FSB"}), "a1", TODAY) is None
    assert TL.score(facts(), overlay(recent={"other": {"by_name": "Sam", "kind": "call", "at": "2026-12-03T10:00:00Z"}}), "a1", TODAY) is None
    only_call = TL.score(facts(email=""), overlay(), "a1", TODAY)
    only_email = TL.score(facts(phone=""), overlay(), "a1", TODAY)
    assert only_call["score"] > only_email["score"] > 0  # a call counts for more than an email


def test_a_follow_up_due_today_goes_first_whatever_the_fit():
    due = TL.score(facts(fit_raw=5.0), overlay(follow_ups={"a1": TODAY}, last={"at": "2026-12-07T10:00:00Z"}), "a1", TODAY)
    assert due["follow_up"] and due["tags"][0] == "Follow-up due" and due["score"] > 10  # even one contacted yesterday
    assert TL.score(facts(fit_raw=5.0), overlay(follow_ups={"a1": TODAY + timedelta(days=2)}), "a1", TODAY)["follow_up"] is False


def test_advisors_pick_in_turns_and_never_get_the_same_business():
    def pool(*ids):
        return [{"business_id": i, "score": 1.0 - n / 100, "follow_up": False} for n, i in enumerate(ids)]
    pools = {"a": pool("x1", "x2", "x3", "x4"), "b": pool("x1", "x2", "x3", "x5")}
    picks = TL.spread(pools, ["a", "b"], set(), size=3)
    ids = {k: [c["business_id"] for c in v] for k, v in picks.items()}
    assert ids == {"a": ["x1", "x3", "x4"], "b": ["x2", "x5"]}  # a: x1, b: x2 (x1 taken), a: x3, b: x5 (x3 taken)... b runs out of its pool
    assert not set(ids["a"]) & set(ids["b"])
    assert TL.spread(pools, ["b", "a"], set(), size=1) == {"b": [pools["b"][0]], "a": [pools["a"][1]]}  # whoever picks first gets the shared best one
    assert TL.rotate(["a", "b", "c"], date(2026, 12, 8)) != TL.rotate(["a", "b", "c"], date(2026, 12, 9))


@pytest.mark.db
async def test_each_advisor_gets_a_list_of_their_own_and_the_report_counts_who_was_contacted(db, monkeypatch):
    w = await world(db)
    monkeypatch.setattr(TL, "SIZE", 3)
    with org_scope(ORG):
        # the viewer holds BN1 too, so the two advisors share a district and must not be given the same business
        for n in range(10, 17):
            db.add(rec(n, f"Shared {n} Ltd", f"BN1 {n}AA", phone=f"01273 2000{n}", email=f"info@shared{n}.co.uk"))
            db.add(PhoneScreening(number=f"+4412732000{n}", tps_status="clear", ctps=False, screened_at=datetime.utcnow(), provider="test"))
        await db.commit()
    async with client(w["t1"]) as one, client(w["tv"]) as two:
        a = (await one.get("/api/territory/today")).json()
        b = (await two.get("/api/territory/today")).json()
        assert a["total"] == 3 and b["total"] == 3 and a["contacted"] == 0 and a["person"]["own"] is True
        ids_a, ids_b = {r["id"] for r in a["rows"]}, {r["id"] for r in b["rows"]}
        assert not ids_a & ids_b  # never the same business for two advisors
        assert [r["rank"] for r in a["rows"]] == [1, 2, 3] and all("channels" in r and "tags" in r for r in a["rows"])
        again = (await one.get("/api/territory/today")).json()
        assert [r["id"] for r in again["rows"]] == [r["id"] for r in a["rows"]]  # the same list all day

        first = a["rows"][0]["id"]
        logged = await one.post(f"/api/territory/business/{first}/activities", json={"kind": "call", "outcome": "no_answer"})
        assert logged.status_code == 200, logged.text
        after = (await one.get("/api/territory/today")).json()
        assert after["contacted"] == 1 and after["rows"][0]["contacted"] is True and after["rows"][0]["contacted_kind"] == "call"
        assert (await two.get("/api/territory/today")).json()["contacted"] == 0  # one advisor's call is not the other's

        rep = (await one.get("/api/territory/today/report")).json()
        assert rep["listed"] == 3 and rep["contacted"] == 1 and [p["name"] for p in rep["advisors"]] == [rep["advisors"][0]["name"]]  # an advisor sees only themselves
    async with client(w["adm"]) as admin:
        rep = (await admin.get("/api/territory/today/report", params={"days": 7})).json()
        assert rep["listed"] >= 6 and rep["contacted"] == 1 and len(rep["advisors"]) >= 2
        assert rep["rate"] == pytest.approx(rep["contacted"] / rep["listed"], abs=0.001)


@pytest.mark.db
async def test_yesterdays_businesses_are_not_listed_again_and_a_late_advisor_gets_a_list_from_what_is_left(db, monkeypatch):
    w = await world(db)
    monkeypatch.setattr(TL, "SIZE", 2)
    with org_scope(ORG):
        for n in range(10, 16):
            db.add(rec(n, f"Spare {n} Ltd", f"BN1 {n}AA", phone=f"01273 3000{n}", email=f"info@spare{n}.co.uk"))
            db.add(PhoneScreening(number=f"+4412733000{n}", tps_status="clear", ctps=False, screened_at=datetime.utcnow(), provider="test"))
        await db.commit()
    async with client(w["t1"]) as one:
        yesterday = TL.uk_today() - timedelta(days=1)
        with org_scope(ORG):
            await TL.build_day(db, ORG, yesterday)
        old = (await one.get("/api/territory/today")).json()
    from sqlalchemy import select

    from app.models.models import TerritoryToday
    with org_scope(ORG):
        listed_before = {r.business_id for r in (await db.execute(select(TerritoryToday).where(TerritoryToday.day == yesterday))).scalars().all()}
    assert listed_before and not listed_before & {r["id"] for r in old["rows"]}
