"""A photo the person uploads really reaches the picture AI, and a logo stays readable."""
import io

import pytest
from PIL import Image

from app.services import brand_kit as BK, logo_overlay as LO, picture_brief as PB, picture_studio as PS
from tests.test_picture_studio import DESIGN, NOTES, _ask, _png, _post, _sent, studio  # noqa: F401

FACE = _png(400, 400)
WITH_PHOTO = {**DESIGN, "contact": "kevin@firm.test", "photo": "The portrait sits in a circle beside the contact line"}


def _pixels(raw):
    with Image.open(io.BytesIO(raw)) as im:
        return im.size, im.convert("RGB").tobytes()


async def test_an_edit_sends_the_uploaded_photo_after_the_picture(monkeypatch):
    seen, _ = await _sent(monkeypatch, "gpt-image-2.6-sunburst", lambda: PS.edit_picture(None, _png(), "add this man", photos=[FACE]))
    files = seen["files"]
    assert [f[0] for f in files] == ["image[]", "image[]"] and _pixels(files[1][1][1]) == _pixels(FACE)
    assert seen["data"]["size"] == "1024x1280"
    assert "Input image 1 is the picture to change" in seen["data"]["prompt"] and "Input image 2 is a real photo" in seen["data"]["prompt"]


async def test_a_new_picture_is_drawn_from_the_photo_and_the_design(monkeypatch):
    prompt = PS.graphic_prompt(WITH_PHOTO, PS.PHOTO_ART, NOTES)
    seen, res = await _sent(monkeypatch, "gpt-image-2.6-flare", lambda: PS.draw_with_photos(None, {}, prompt, [FACE]))
    sent = seen["data"]["prompt"]
    assert seen["url"].endswith("/images/edits") and _pixels(seen["files"][0][1][1]) == _pixels(FACE)
    for words in (DESIGN["headline"], "kevin@firm.test", "beside the contact line", "same face", NOTES["room"]):
        assert words in sent
    assert res["imagePrompt"] == prompt and "input_fidelity" not in seen["data"]


async def test_an_engine_that_takes_no_photos_never_invents_one(monkeypatch):
    for call in (lambda: PS.draw_with_photos(None, {}, "x", [FACE]), lambda: PS.edit_picture(None, _png(), "x", photos=[FACE])):
        with pytest.raises(PS.PhotoProblem):
            await _sent(monkeypatch, "fal-ai/flux", call)


def test_a_later_drawing_without_the_photo_does_not_mention_it():
    prompt = PS.graphic_prompt(WITH_PHOTO, PS.PHOTO_ART, NOTES)
    left = PS.without_photos(PS.prompt_after(prompt, "make it blue"))
    assert "portrait" not in left and left.endswith("Change requested: make it blue.") and DESIGN["headline"] in left
    assert PS.without_photos("A cafe.") == "A cafe."


def test_only_contact_details_that_were_given_are_shown():
    assert PS.given_contact("Kevin, Kevin@firm.test", "mail kevin@firm.test") == "Kevin, Kevin@firm.test"
    assert PS.given_contact("info@firm.test", "mail kevin@firm.test") == ""
    assert PS.given_contact("Call 020 7946 0000", "ring 02079460000") and not PS.given_contact("Call 020 7946 0001", "ring 02079460000")
    assert PS.photo_ids([{"id": "med_a"}, "med_a", "http://evil", None]) == ["med_a"]


def test_a_sideways_phone_photo_is_turned_upright():
    out, exif = io.BytesIO(), Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (400, 200), "red").save(out, "JPEG", exif=exif)
    assert _pixels(PS._as_png(out.getvalue()))[0] == (200, 400)


def test_the_planner_says_whether_a_photo_is_the_picture_or_part_of_it():
    from app.api.scheduler import _extract_plan_from_text
    from tests.test_social_mail_time_pictures import _reply

    pics = [{"id": "med_a", "url": "/m/a.jpg"}]
    inside = _extract_plan_from_text(_reply({"posts": [{"headline": "A", "pictures": [1], "pictureUse": "inside"}]}), "2026-12-22", set(), pics)["posts"][0]
    assert inside["ownPhotos"] == ["med_a"] and "media" not in inside
    whole = _extract_plan_from_text(_reply({"posts": [{"headline": "A", "pictures": [1]}]}), "2026-12-22", set(), pics)["posts"][0]
    assert whole["media"][0]["id"] == "med_a" and "ownPhotos" not in whole


def _solid(colour, size=(1000, 1000), mode="RGB", fmt="PNG"):
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, fmt)
    return out.getvalue()


@pytest.mark.parametrize("behind,logo,plate", [((40, 60, 100), (10, 30, 70, 255), 255), ((92, 112, 150), (16, 48, 80, 255), 255), ((250, 250, 250), (10, 30, 70, 255), None), ((250, 250, 250), (255, 255, 255, 255), 20)])
def test_a_logo_gets_a_plate_only_where_it_would_melt_in(behind, logo, plate):
    done = LO.place_logo(_solid(behind), _solid(logo, (200, 100), "RGBA"))
    with Image.open(io.BytesIO(done)) as im:
        r = im.convert("RGB").getpixel((1000 - 40 - 90, 1000 - 40 - 90 - 8))[0]
    assert abs(r - (behind[0] if plate is None else plate)) < 30


@pytest.mark.parametrize("behind,backed", [((40, 60, 100), True), ((250, 250, 250), False)])
def test_the_brand_kit_backs_a_logo_that_would_melt_in(behind, backed):
    k = BK.clean({"enabled": True, "template": "none", "logoUrl": "/api/scheduler/media/aaaaaaaaaaaaaaaa.png", "logoPosition": "top_left"})
    spot = BK._logo_spot(k, Image.new("RGBA", (200, 100), (10, 30, 70, 255)), 1000, 1000, Image.new("RGBA", (1000, 1000), behind))
    assert spot["backed"] is backed


@pytest.fixture
async def face(db):
    from app.models.models import SocialMedia
    from app.services.media_store import local_media_path, store_image_bytes

    url = store_image_bytes(FACE, "image/png")
    db.add(SocialMedia(id="med_face", kind="image", url=url, name="kevin.png"))
    await db.commit()
    yield "med_face"
    local_media_path(url).unlink(missing_ok=True)


@pytest.mark.db
async def test_the_chat_card_carries_the_photo(db):
    await _post(db)
    t = await _ask(db, {"focusPostId": "v2_a", "pictures": [{"id": "med_face", "name": "kevin.png"}]}, {"request": "add him", "action": "change"})
    assert t.proposals[0]["params"]["pictures"] == ["med_face"]


@pytest.mark.db
async def test_the_photo_reaches_the_edit_and_the_new_picture(client, db, studio, face, monkeypatch):  # noqa: F811
    await _post(db)
    url = "/api/scheduler/generate-image"
    assert (await client.post(url, json={"postId": "v2_a", "mode": "edit", "change": "add him", "pictures": [face]})).json()["edited"]
    assert studio["edits"][0][2]["photos"] == [FACE]
    assert (await client.post(url, json={"postId": "v2_a", "mode": "edit", "change": "x", "pictures": ["med_gone"]})).status_code == 400
    seen = {}

    async def draw(_db, _payload, _prompt, photos=None, **_kw):
        seen["photos"] = photos
        raise PS.PhotoProblem(PS.NO_PHOTO_AI)

    monkeypatch.setattr("app.api.scheduler._image_with_backup", draw)
    res = (await client.post(url, json={"postId": "v2_a", "mode": "new", "change": "use him", "pictures": [face]})).json()
    assert seen["photos"] == [FACE] and studio["brief"]["photos"] == 1 and res["status"] == "error" and res["warning"] == PS.NO_PHOTO_AI


@pytest.mark.db
async def test_an_added_photo_keeps_clear_of_the_brand_bar(client, db, studio, face):  # noqa: F811
    await _post(db)
    row = await BK._row(db)
    row.data = {"brandKit": {"enabled": True, "template": "footer"}}
    await db.commit()
    await client.post("/api/scheduler/generate-image", json={"postId": "v2_a", "mode": "edit", "change": "add him", "pictures": [face]})
    assert "bottom 12%" in studio["edits"][0][2]["room"]


@pytest.mark.db
async def test_a_planned_posts_photo_survives_the_queue(client, db, face, monkeypatch):
    from sqlalchemy.future import select

    from app.models.models import SocialGenJob
    from app.services import generation_queue as Q

    await _post(db)
    res = await client.post("/api/scheduler/generate", json={"groups": [{"postIds": ["v2_a"], "plan": "p", "headline": "h", "ownPhotos": [face]}]})
    assert res.status_code == 200, res.text
    job = (await db.execute(select(SocialGenJob))).scalars().first()
    assert job.options["own_photos"] == [face] and job.skip_image is False
    seen = {}

    async def draw(_db, _payload, prompt, photos=None, **_kw):
        seen["photos"] = photos
        return {"imageUrl": "https://cdn.test/new.png"}

    async def write(**kw):
        seen["brief"] = kw
        return PS.graphic_prompt(WITH_PHOTO, PS.PHOTO_ART, NOTES)

    monkeypatch.setattr("app.api.scheduler._image_with_backup", draw)
    monkeypatch.setattr("app.api.scheduler._host_image", lambda url, request: url)
    monkeypatch.setattr(PB, "write_picture_prompt", write)
    await Q._run_image(Q._job_dict(job))
    assert seen["photos"] == [FACE] and seen["brief"]["photos"] == 1


@pytest.mark.parametrize("said,drops", [("remove my photo", True), ("same again without the man", True), ("take out Kevin's headshot", True), ("without changing the photo", False),
                                        ("remove the photo background", False), ("no text on the photo", False), ("make it brighter", False), ("", False),
                                        ("Create a post. " + "Small firms deserve support. " * 10 + "No person should face this alone.", False), ("Small firms deserve support. " * 10 + "Leave out my photo.", True)])
def test_when_they_want_their_photo_left_out(said, drops):
    assert PS.drops_photo(said) is drops


@pytest.fixture
def drawn(monkeypatch, studio):  # noqa: F811
    """Every picture the fake AI makes is a real stored file, as on the server."""
    from app.services.media_store import local_media_path, store_image_bytes

    made = []

    def host(_url, _request):
        made.append(store_image_bytes(_png(300, 300 + len(made)), "image/png"))
        return made[-1]

    async def draw(_db, _payload, prompt, photos=None, **_kw):
        studio["photos"] = photos
        return {"imageUrl": "x", "imagePrompt": prompt}

    monkeypatch.setattr("app.api.scheduler._host_image", host)
    monkeypatch.setattr("app.api.scheduler._image_with_backup", draw)
    yield studio
    for url in made:
        local_media_path(url).unlink(missing_ok=True)


async def _redraw(client, db, **body):
    from app.models.models import SocialPost

    res = (await client.post("/api/scheduler/generate-image", json={"postId": "v2_a", "mode": "new", **body})).json()
    assert res["status"] == "ok", res
    post = await db.get(SocialPost, "v2_a")
    post.image_url, post.image_prompt = res["imageUrl"], res["imagePrompt"]  # the browser saves what it got
    await db.commit()
    return res


@pytest.mark.db
async def test_redraws_and_edits_keep_the_photo_until_it_is_taken_out(client, db, drawn, face):
    await _post(db)
    await _redraw(client, db, pictures=[face])
    for body in ({}, {"change": "warmer"}, {"mode": "", "prompt": "Scales."}):
        drawn["photos"] = None
        await _redraw(client, db, **body)
        assert drawn["photos"] == [FACE], body
    await _redraw(client, db, mode="edit", change="bluer")
    assert "photos" not in drawn["edits"][-1][2]  # the picture being changed already shows it
    await _redraw(client, db)
    assert drawn["photos"] == [FACE] and drawn["brief"]["photos"] == 1
    await _redraw(client, db, change="without my photo")
    assert not drawn["photos"]
    await _redraw(client, db)
    assert not drawn["photos"]


@pytest.mark.db
async def test_a_photo_added_joins_the_first_and_a_swap_takes_its_place(client, db, drawn, face):
    from app.models.models import SocialMedia

    other = SocialMedia(id="med_other", kind="image", url=(await db.get(SocialMedia, face)).url, name="sam.png")
    db.add(other)
    await _post(db)
    await _redraw(client, db, pictures=[face])
    await _redraw(client, db, mode="edit", change="add this person too", pictures=["med_other"])
    await _redraw(client, db)
    assert len(drawn["photos"]) == 2
    await _redraw(client, db, mode="edit", change="use this photo instead", pictures=["med_other"])
    await _redraw(client, db)
    assert len(drawn["photos"]) == 1


@pytest.mark.db
async def test_a_photo_deleted_from_the_library_is_left_out_and_said(client, db, drawn, face):
    from app.models.models import SocialMedia

    await _post(db)
    await _redraw(client, db, pictures=[face])
    await db.delete(await db.get(SocialMedia, face))
    await db.commit()
    res = await _redraw(client, db)
    assert not drawn["photos"] and "no longer in your library" in res["warning"]


@pytest.mark.db
async def test_a_post_that_is_just_their_upload_is_redrawn_around_it(client, db, drawn, face):
    from app.models.models import SocialMedia

    photo = await db.get(SocialMedia, face)
    await _post(db, image_url=photo.url, image_prompt=None)
    await _redraw(client, db)
    assert drawn["photos"] == [FACE]


@pytest.mark.db
async def test_the_queue_draws_a_post_again_with_its_photo(client, db, drawn, face):
    from sqlalchemy.future import select

    from app.models.models import SocialGenJob
    from app.services import generation_queue as Q

    await _post(db)
    await _redraw(client, db, pictures=[face])
    for ask, want in (("write it again", [FACE]), ("again without the photo", None)):
        drawn["photos"] = None
        await Q.enqueue(db, [{"post_ids": ["v2_a"], "plan": "p", "headline": "h", "ask": ask}])
        await db.commit()
        job = (await db.execute(select(SocialGenJob).where(SocialGenJob.state == "queued"))).scalars().first()
        await Q._run_image(Q._job_dict(job))
        assert drawn["photos"] == want, ask
        await db.refresh(job)
        assert job.state == "done", job.error


@pytest.mark.db
async def test_a_photo_is_not_forgotten_when_the_first_drawing_failed(client, db, drawn, face, monkeypatch):
    from sqlalchemy.future import select

    from app.api import scheduler as S
    from app.models.models import SocialGenJob, SocialMedia, SocialPost
    from app.services import generation_queue as Q

    works = S._image_with_backup

    async def broken(*_a, **_kw):
        raise RuntimeError("down")

    await _post(db, image_url=None)
    await Q.enqueue(db, [{"post_ids": ["v2_a"], "plan": "p", "headline": "h", "own_photos": [face]}])
    await db.commit()
    job = (await db.execute(select(SocialGenJob))).scalars().first()
    monkeypatch.setattr(S, "_image_with_backup", broken)
    await Q._run_image(Q._job_dict(job))
    await db.refresh(job)
    assert job.state == "failed"
    monkeypatch.setattr(S, "_image_with_backup", works)
    res = (await client.post("/api/scheduler/generate-image", json={"postId": "v2_a", "mode": "new"})).json()
    assert res["status"] == "ok" and drawn["photos"] == [FACE]
    drawn["photos"] = None
    post = await db.get(SocialPost, "v2_a")
    await S._draw_missing_image(db, post, None)
    assert drawn["photos"] == [FACE]
    row = (await db.execute(select(SocialMedia).where(SocialMedia.url == post.image_url))).scalars().first()
    assert row.made_from == [face]


@pytest.mark.db
async def test_the_column_is_added_to_an_older_database(db):
    from sqlalchemy import text

    from app.api.scheduler import _repair_social_posts_schema
    from app.database import engine

    await db.commit()
    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE social_media DROP COLUMN made_from"))
    await _repair_social_posts_schema()
    async with engine.begin() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_name = 'social_media' AND column_name = 'made_from'"))).scalar() == 1


def test_a_redraw_keeps_the_contact_details_until_they_are_taken_out():
    prompt = PS.graphic_prompt(WITH_PHOTO, PS.PHOTO_ART, NOTES)
    assert PS.contact_kept(prompt) == "kevin@firm.test" and PS.contact_kept(prompt, "without the email") == ""
    assert PS.contact_kept(PS.prompt_after(prompt, "use sam@firm.test.")) == "sam@firm.test"
    assert PS.contact_kept(PS.prompt_after(prompt, "remove the email address")) == "" and PS.contact_kept("Scales.") == ""


@pytest.mark.db
async def test_the_redraw_button_passes_the_contact_on(client, db, drawn, face):
    await _post(db, image_prompt=PS.graphic_prompt(WITH_PHOTO, PS.PHOTO_ART, NOTES))
    await _redraw(client, db)
    assert drawn["brief"]["contact"] == "kevin@firm.test"
