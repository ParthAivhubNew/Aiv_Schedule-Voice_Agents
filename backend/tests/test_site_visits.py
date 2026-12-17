"""Website visitors and questions across calls: links in campaign emails to the organisation's own site carry a signed tag, the snippet's
beacon names a visitor only from that tag, other sites are ignored, and one organisation never sees another's visits."""
import httpx
import pytest

from app.services import call_questions as CQ
from app.services import site_visits as SV


def test_only_links_to_your_own_site_are_tagged_and_the_tag_cannot_be_forged():
    text = "See https://www.acme.co.uk/pricing?x=1. Or https://other.com/a, and https://acme.co.uk"
    out = SV.tag_text(text, "en_1", ["acme.co.uk"])
    tag = SV.visit_tag("en_1")
    assert f"https://www.acme.co.uk/pricing?x=1&aiv={tag}." in out
    assert "https://other.com/a," in out and f"https://acme.co.uk?aiv={tag}" in out
    assert SV.read_tag(tag) == "en_1"
    assert SV.read_tag("en_2." + tag.split(".")[1]) == "" and SV.read_tag("junk") == ""
    assert SV.tag_text(text, "en_1", []) == text
    assert SV.clean_domains(["https://www.Acme.co.uk/x", "acme.co.uk", "nodot", ""]) == ["acme.co.uk"]


def test_questions_are_taken_from_the_other_persons_words_and_grouped_across_calls():
    calls = [
        [{"who": "agent", "text": "How are you today?"}, {"who": "them", "text": "So how much does it cost? Who is this?"}],
        [{"who": "them", "text": "Okay, how much does it cost?"}, "Prospect: Do you have any customers in Leeds?"],
        [{"who": "them", "text": "Hello?"}],
    ]
    got = CQ.group(calls)
    assert got[0] == {"question": "How much does it cost?", "calls": 2, "topic": "Price"}
    assert {"question": "Do you have any customers in Leeds?", "calls": 1, "topic": "Proof"} in got
    assert all("today" not in q["question"] for q in got)


def _http():
    from app.main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.db
async def test_a_visit_from_a_campaign_email_is_named_and_others_are_counted_without_a_name(client, db):
    from app.core.tenancy import org_scope
    from app.models.models import EmailCampaign, EmailEnrollment, LeadAccount, SiteVisit
    from app.public_api import core

    core._WINDOWS.clear()
    r = await client.put("/api/site/tracker", json={"domains": ["https://www.acme.co.uk"]})
    assert r.status_code == 200, r.text
    key = r.json()["key"]
    assert key in r.json()["snippet"]
    with org_scope("org_default"):
        db.add(LeadAccount(id="la_sv", name="Bright Cafe"))
        db.add(EmailCampaign(id="c_sv", name="Spring"))
        await db.flush()
        db.add(EmailEnrollment(id="en_sv", campaign_id="c_sv", email="ann@brightcafe.co.uk", lead_id="la_sv", status="active"))
        await db.commit()
    tag = SV.visit_tag("en_sv")
    async with _http() as c:
        js = await c.get(f"/api/v/{key}/t.js")
        assert js.status_code == 200 and "sendBeacon" in js.text
        assert (await c.post(f"/api/v/{key}/hit", content=f'{{"vid":"v1","tag":"{tag}","url":"https://acme.co.uk/pricing","title":"Pricing"}}')).status_code == 204
        assert (await c.post(f"/api/v/{key}/hit", content='{"vid":"v1","url":"https://acme.co.uk/about"}')).status_code == 204
        assert (await c.post(f"/api/v/{key}/hit", content='{"vid":"v2","tag":"forged.abc","url":"https://acme.co.uk/"}')).status_code == 204
        assert (await c.post(f"/api/v/{key}/hit", content='{"vid":"v3","url":"https://evil.com/"}')).status_code == 204
        assert (await c.post("/api/v/st_nosuchkey123/hit", content="{}")).status_code == 404
    got = (await client.get("/api/site/visitors")).json()
    assert got["page_views"] == 3 and got["anonymous_visitors"] == 1
    assert got["known"][0]["company"] == "Bright Cafe" and got["known"][0]["views"] == 2
    assert sorted(got["known"][0]["pages"]) == ["https://acme.co.uk/about", "https://acme.co.uk/pricing"]
    with org_scope("org_other"):
        assert (await db.execute(__import__("sqlalchemy").select(SiteVisit))).scalars().all() == []
