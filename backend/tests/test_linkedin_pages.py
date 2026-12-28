"""One LinkedIn login, many company pages: the user ticks which to connect and posts go out as the page. LinkedIn is faked."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.services import linkedin_pages as L
from app.services import social_publisher as P

NAMES = {"11": "Oak Cafe", "22": "Oak Bakery", "33": "Not mine to post"}


@pytest.fixture
def linkedin(monkeypatch):
    calls = []

    def answer(req):
        path = req.url.path
        calls.append((req.method, path + ("?" + req.url.query.decode() if req.url.query else ""), req))
        if path.endswith("/accessToken"):
            return httpx.Response(200, json={"access_token": "new", "refresh_token": "r2", "expires_in": 5000000})
        if path == "/rest/organizationAcls":
            return httpx.Response(200, json={"elements": [
                {"role": "ADMINISTRATOR", "organization": "urn:li:organization:11", "state": "APPROVED"},
                {"role": "CONTENT_ADMINISTRATOR", "organizationTarget": "urn:li:organizationBrand:22", "state": "APPROVED"},
                {"role": "ANALYST", "organization": "urn:li:organization:33", "state": "APPROVED"}]})
        if path == "/rest/organizationsLookup":
            return httpx.Response(200, json={"results": {k: {"localizedName": v} for k, v in NAMES.items()}})
        if path.startswith("/rest/organizations/"):
            return httpx.Response(200, json={"localizedName": NAMES[path.rsplit("/", 1)[1]]})
        if path == "/rest/images" and req.method == "POST":
            return httpx.Response(200, json={"value": {"uploadUrl": "https://up.test/i", "image": f"urn:li:image:{len(calls)}"}})
        if path == "/rest/videos" and req.method == "POST":
            if b"finalize" in req.url.query:
                return httpx.Response(200)
            return httpx.Response(200, json={"value": {"video": "urn:li:video:1", "uploadToken": "", "uploadInstructions": [
                {"uploadUrl": "https://up.test/a", "firstByte": 0, "lastByte": 2}, {"uploadUrl": "https://up.test/b", "firstByte": 3, "lastByte": 4}]}})
        if path.startswith(("/rest/images/", "/rest/videos/")):
            return httpx.Response(200, json={"status": "AVAILABLE"})
        if req.url.host == "up.test":
            return httpx.Response(201, headers={"etag": f'"{path}"'})
        if path == "/rest/posts" or path.endswith("/comments"):
            return httpx.Response(201, headers={"x-restli-id": "urn:li:share:9"})
        return httpx.Response(500, text="unexpected " + path)

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(answer), **k))
    return calls


def _page(id="p1", org="11", name="Oak Cafe"):
    return SimpleNamespace(id=id, platform="linkedin", handle=name, label=name, account_id=org, access_token="t", status="connected",
                           is_default=True, extra={"authorType": "organization", "orgId": org})


async def test_only_pages_this_person_may_post_to_are_listed(linkedin):
    assert await L.list_pages("t") == ([{"id": "22", "name": "Oak Bakery"}, {"id": "11", "name": "Oak Cafe"}], "")


async def test_a_post_goes_out_as_the_page(linkedin, monkeypatch):
    async def raw(url, kind="image"):
        return b"abcde", "image/png"

    monkeypatch.setattr(P, "media_bytes", raw)
    res = await P.publish_to_account(_page(), "Hi (all) #oak_cafe", media=[{"url": "a", "kind": "image", "alt": "A"}, {"url": "b", "kind": "image"}],
                                     first_comment="First")
    assert res["ok"] and res["firstComment"]["ok"]
    body = json.loads(next(r for m, p, r in linkedin if p == "/rest/posts").content)
    assert body["author"] == "urn:li:organization:11"
    assert body["commentary"] == "Hi \\(all\\) {hashtag|\\#|oak\\_cafe}"
    assert len(body["content"]["multiImage"]["images"]) == 2
    comment = json.loads(next(r for m, p, r in linkedin if p.endswith("/comments")).content)
    assert comment["actor"] == "urn:li:organization:11"


async def test_a_video_is_sent_in_its_parts(linkedin, monkeypatch):
    async def raw(url, kind="image"):
        return b"abcde", "video/mp4"

    monkeypatch.setattr(P, "media_bytes", raw)
    res = await P.publish_to_account(_page(), "Clip", media=[{"url": "v", "kind": "video"}])
    assert res["ok"]
    assert [r.content for m, p, r in linkedin if m == "PUT"] == [b"abc", b"de"]
    done = json.loads(next(r for m, p, r in linkedin if "finalize" in p).content)["finalizeUploadRequest"]
    assert done["uploadedPartIds"] == ["/a", "/b"]


async def test_checking_a_page_keeps_the_pages_name(linkedin):
    assert (await P.test_account(_page()))["handle"] == "Oak Cafe"


def test_text_that_linkedin_would_cut_is_escaped():
    assert L.commentary("C# at a@b.co https://x.co/#top_1") == "C\\# at a\\@b.co https://x.co/\\#top\\_1"


@pytest.mark.db
async def test_the_user_ticks_pages_and_picks_the_default(client, db, linkedin):
    from sqlalchemy import select

    from app.models.models import SocialAccount, SocialPost
    from app.services import social_oauth as O

    db.add(SocialAccount(id="me", platform="linkedin", handle="Sam Lee", account_id="abc", access_token="t", is_default=True, status="connected", extra={}))
    db.add(SocialPost(id="v2_p", title="T", copy="Hi", channels=["linkedin"], status="approved"))
    await db.commit()
    app = {"clientId": "c", "clientSecret": "s", "redirectUri": "https://x.test/cb", "callbackUrl": ""}
    url = "/api/scheduler/accounts/linkedin-pages/" + (await O._begin_page_choice(db, app, "code"))["choose"]
    shown = (await client.get(url)).json()
    assert [p["name"] for p in shown["pages"]] == ["Oak Bakery", "Oak Cafe"] and shown["currentDefault"]["name"] == "Sam Lee"
    assert "new" not in json.dumps(shown)
    assert (await client.post(url, json={"pages": ["33"]})).status_code == 400
    res = await client.post(url, json={"pages": ["22"], "defaultPage": "22"})
    assert res.json() == {"status": "ok", "connected": 1, "keptPosts": 1, "keptOn": "Sam Lee"}
    db.expire_all()
    rows = {a.handle: a for a in (await db.execute(select(SocialAccount))).scalars().all()}
    assert set(rows) == {"Sam Lee", "Oak Bakery"} and rows["Oak Bakery"].is_default and not rows["Sam Lee"].is_default
    assert P._linkedin_author(rows["Oak Bakery"]) == "urn:li:organization:22"
    assert (await client.get(url)).status_code == 404


@pytest.mark.db
async def test_another_company_cannot_open_the_page_list(client, db, linkedin):
    from app.core.tenancy import org_scope
    from app.database import AsyncSessionLocal
    from app.models.models import Organization
    from app.services import social_oauth as O

    db.add(Organization(id="org_other", name="Other", slug="other"))
    await db.commit()
    with org_scope("org_other"):
        async with AsyncSessionLocal() as other:
            made = await O._begin_page_choice(other, {"clientId": "c", "clientSecret": "s", "redirectUri": "https://x.test/cb", "callbackUrl": ""}, "code")
    assert (await client.get("/api/scheduler/accounts/linkedin-pages/" + made["choose"])).status_code == 404


@pytest.mark.db
async def test_renewing_one_page_renews_the_others_from_the_same_login(client, db, linkedin):
    from app.models.models import SocialAccount
    from app.services import social_tokens as T

    for i, org, ref in (("p1", "11", "r1"), ("p2", "22", "r1"), ("p3", "33", "else")):
        db.add(SocialAccount(id=i, platform="linkedin", account_id=org, handle=org, access_token="old", refresh_token=ref, status="connected",
                             expires_at=datetime.utcnow() + timedelta(minutes=1), extra={"authorType": "organization", "orgId": org}))
    await db.commit()
    assert (await T.ensure_fresh_token(db, await db.get(SocialAccount, "p1")))["refreshed"]
    db.expire_all()
    assert [P.account_access_token(await db.get(SocialAccount, i)) for i in ("p1", "p2", "p3")] == ["new", "new", "old"]


@pytest.mark.db
async def test_the_whole_sign_in_leads_to_the_page_list(client, anon, db, linkedin, monkeypatch):
    monkeypatch.setenv("LINKEDIN_PAGE_OAUTH_CLIENT_ID", "c")
    monkeypatch.setenv("LINKEDIN_PAGE_OAUTH_CLIENT_SECRET", "s")
    start = (await client.get("/api/scheduler/oauth/linkedin_page/start")).json()
    query = httpx.URL(start["authUrl"]).params
    assert "w_organization_social" in query["scope"] and "openid" not in query["scope"]
    assert query["redirect_uri"].endswith("/oauth/linkedin_page/callback")
    back = await anon.get("/api/scheduler/oauth/linkedin_page/callback", params={"code": "x", "state": query["state"]})
    assert back.status_code == 200 and '"choose": "' in back.text and "Now choose your" in back.text
