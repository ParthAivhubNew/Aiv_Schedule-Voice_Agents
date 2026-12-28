"""Our own extension: people sign in with their normal Outreach account under the built-in client. No partner key, no consent, no sign-up."""
import pytest
from sqlalchemy.future import select

from app.services import embed as EM
from app.services import partners as PT
from tests.conftest import make_user
from tests.test_embed import quiet_limits  # noqa: F401  (shared fixture)

PW = "Str0ng-pass!"
EXT = f"chrome-extension://{PT.OWN_EXTENSION_ID}"
RET = f"https://{PT.OWN_EXTENSION_ID}.chromiumapp.org/cb"


def _as(token):
    return {"Authorization": f"Bearer {token}"}


async def _run(anon, action, data):
    return await anon.post("/api/v1/run", json={"plugin": "auth", "action": action, "data": {"client_id": PT.FIRST_PARTY_CLIENT_ID, **data}},
                           headers={"Origin": EXT})


@pytest.fixture
async def own(db):
    from app.core.platform import platform_org_id
    from app.models.models import Organization, Partner

    if await db.get(Organization, platform_org_id()) is None:
        db.add(Organization(id=platform_org_id(), name="platform", slug="platform-test", status="platform"))
        await db.commit()
    await PT.ensure_first_party()
    await PT.ensure_first_party()  # a second start changes nothing
    rows = (await db.execute(select(Partner).where(Partner.client_id == PT.FIRST_PARTY_CLIENT_ID))).scalars().all()
    assert len(rows) == 1 and rows[0].status == "live" and not rows[0].webhook_url
    return rows[0]


async def _sign_in(anon, user, component="api"):
    state = (await _run(anon, "connect", {"component": component, "return_url": RET})).json()["state"]
    info = (await anon.get("/api/embed/connect/info", headers=_as(state))).json()
    login = await anon.post("/api/embed/connect/login", json={"email": user, "password": PW}, headers=_as(state))
    return info, login


@pytest.mark.db
async def test_a_member_who_is_not_an_admin_signs_in_as_themselves_with_no_consent(anon, db, own):
    await make_user(db, "ana", "Admin", org_id="org_shop")
    await make_user(db, "max", "Operator", org_id="org_shop")
    info, login = await _sign_in(anon, "max")
    assert info["firstParty"] is True and info["test"] is False
    assert login.status_code == 200, login.text
    ex = await _run(anon, "exchange", {"code": login.json()["code"]})
    assert ex.status_code == 200, ex.text
    ctx = await EM.context(ex.json()["token"])
    assert ctx["operator_id"] == "op_max" and ctx["org_id"] == "org_shop" and ctx["first_party"] and not ctx["is_admin"]
    from app.core.accounts import effective_access
    from app.core import permissions as P
    from app.models.models import Operator

    own_perms = (await effective_access(db, await db.get(Operator, "op_max")))[1]
    assert all(P.rank(v) <= P.rank(own_perms.get(k)) for k, v in ctx["perms"].items())
    fresh = await _run(anon, "refresh", {"token": ex.json()["token"]})
    assert fresh.status_code == 200 and (await EM.context(fresh.json()["token"]))["operator_id"] == "op_max"


@pytest.mark.db
async def test_two_people_of_one_account_each_keep_their_own_identity(anon, db, own):
    await make_user(db, "ana", "Admin", org_id="org_two")
    await make_user(db, "bob", "Operator", org_id="org_two")
    _, a = await _sign_in(anon, "ana")
    anon.cookies.clear()
    _, b = await _sign_in(anon, "bob")
    ta = (await _run(anon, "exchange", {"code": a.json()["code"]})).json()["token"]
    tb = (await _run(anon, "exchange", {"code": b.json()["code"]})).json()["token"]
    EM.forget()
    assert (await EM.context(ta))["operator_id"] == "op_ana"
    assert (await EM.context(tb))["operator_id"] == "op_bob"


@pytest.mark.db
async def test_a_disabled_person_loses_the_extension_at_once(anon, db, own):
    from app.models.models import Operator

    await make_user(db, "zed", "Operator", org_id="org_off")
    _, login = await _sign_in(anon, "zed")
    token = (await _run(anon, "exchange", {"code": login.json()["code"]})).json()["token"]
    op = await db.get(Operator, "op_zed")
    op.is_active = False
    await db.commit()
    EM.forget()
    assert await EM.context(token) is None


@pytest.mark.db
async def test_no_sign_up_and_no_partner_login_through_the_built_in_client(anon, db, own):
    state = (await _run(anon, "connect", {"component": "api", "return_url": RET})).json()["state"]
    r = await anon.post("/api/embed/connect/signup", json={"email": "new@example.test", "password": PW, "company": "New", "name": "N"},
                        headers=_as(state))
    assert r.status_code == 403
    for action in ("signup", "login", "forgot_password"):
        assert (await _run(anon, action, {"email": "x@example.test", "password": PW})).status_code == 403


@pytest.mark.db
async def test_wrong_password_is_still_refused(anon, db, own):
    await make_user(db, "kim", "Operator", org_id="org_kim")
    state = (await _run(anon, "connect", {"component": "api", "return_url": RET})).json()["state"]
    r = await anon.post("/api/embed/connect/login", json={"email": "kim", "password": "wrong-one"}, headers=_as(state))
    assert r.status_code == 401


@pytest.mark.db
async def test_a_returning_browser_signs_a_member_in_without_the_password(anon, db, own):
    await make_user(db, "lee", "Operator", org_id="org_lee")
    _, login = await _sign_in(anon, "lee")
    assert login.status_code == 200
    state = (await _run(anon, "connect", {"component": "api", "return_url": RET})).json()["state"]
    back = await anon.post("/api/embed/connect/resume", json={}, headers=_as(state))
    assert back.status_code == 200, back.text
    token = (await _run(anon, "exchange", {"code": back.json()["code"]})).json()["token"]
    assert (await EM.context(token))["operator_id"] == "op_lee"


def test_our_build_uses_the_built_in_client_by_default():
    import json

    from app import partner_kit as K

    files = K.own_extension_files(host="https://app.example/")
    assert json.loads(files["config.json"])["clientId"] == PT.FIRST_PARTY_CLIENT_ID


@pytest.mark.db
async def test_the_panel_card_works_for_a_member_with_their_own_pass(anon, db, own):
    await make_user(db, "ria", "Admin", org_id="org_card")
    _, login = await _sign_in(anon, "ria")
    token = (await _run(anon, "exchange", {"code": login.json()["code"]})).json()["token"]
    for plugin, action, data in (("leads", "company.lookup", {"domain": "nobody.example"}), ("leads", "journey.list", None)):
        r = await anon.post("/api/v1/run", json={"plugin": plugin, "action": action, "data": data or {}},
                            headers={**_as(token), "Origin": EXT})
        assert r.status_code in (200, 402), (plugin, action, r.text)  # 402: the test account has no plan; never refused for permission


@pytest.mark.db
async def test_home_reads_todays_linkedin_tasks(anon, db, own):
    await make_user(db, "uma", "Admin", org_id="org_home")
    _, login = await _sign_in(anon, "uma")
    token = (await _run(anon, "exchange", {"code": login.json()["code"]})).json()["token"]
    r = await anon.post("/api/v1/run", json={"plugin": "leads", "action": "linkedin.tasks_due", "data": {}}, headers={**_as(token), "Origin": EXT})
    assert r.status_code in (200, 402), r.text
    if r.status_code == 200:
        assert r.json()["tasks"] == []


def test_only_our_build_is_a_tool_and_partner_builds_keep_their_screens():
    import json

    from app import partner_kit as K

    assert json.loads(K.own_extension_files(host="https://app.example/")["config.json"])["tool"] is True
    assert "tool" not in json.loads((K._EXTENSION / "config.json").read_text(encoding="utf-8"))


def test_the_store_zip_meets_the_store_rules():
    import io
    import json
    import zipfile

    from app import partner_kit as K

    z = zipfile.ZipFile(io.BytesIO(K.build_store_extension(host="https://app.example/")))
    manifest = json.loads(z.read("manifest.json"))
    assert "key" not in manifest and len(manifest["description"]) <= 132
    assert json.loads(z.read("config.json"))["host"] == "https://app.example"
