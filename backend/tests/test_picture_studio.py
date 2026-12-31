"""Finished post graphics, changing a post's own picture, and the chat tool that asks for both."""
import base64
import io
import json

import pytest
from PIL import Image

from app.services import picture_brief as PB, picture_chat as PC, picture_studio as PS
from app.services import post_writer as P

DESIGN = {"scene": "Brass scales stand beside two law books on a bright desk by a window", "look": "soft morning light", "layout": "side", "tag": "Day 1: Legal advice",
          "headline": "You don't have to face business problems alone", "intro": "Running a small business means making decisions every day.",
          "points": [{"text": "Contract disputes", "icon": "document"}, {"text": "Customer issues", "icon": "people"}],
          "callout": {"title": "Food for thought", "text": "Would you know who to call?"}}
NOTES = {"room": "Leave the top left area as calm, plain background.", "colours": "Colour palette: #00857A."}


def _png(w=1024, h=1280):
    out = io.BytesIO()
    im = Image.new("RGB", (w, h), (250, 250, 250))
    im.paste((10, 120, 110), (0, 0, w // 2, h // 2))
    im.save(out, "PNG")
    return out.getvalue()


def test_a_graphic_keeps_its_exact_words_and_gets_no_photo_rules():
    prompt = PS.graphic_prompt(DESIGN, PS.PHOTO_ART, NOTES, "FSB")
    for words in (DESIGN["headline"], "Day 1: Legal advice", "Contract disputes", "Would you know who to call?", "#00857A", "top left"):
        assert words in prompt
    sent = P.finish_prompt(prompt, "editorial")
    assert P.NO_TEXT not in sent and sent.count("Style:") == 1 and len(prompt) < 4000
    assert P.alt_from_prompt(prompt) == "Graphic with the headline: You don't have to face business problems alone. " + DESIGN["scene"]
    assert P.NO_TEXT in PS.photo_from(prompt) and DESIGN["headline"] not in PS.photo_from(prompt)
    assert PS.graphic_prompt({"scene": DESIGN["scene"]}, "", NOTES) == ""


@pytest.mark.parametrize("look,about,want", [
    ("post_graphic", "", True), ("editorial", "", False), ("post_graphic", "a picture without text", False), ("post_graphic", "just a photo please", False),
    ("editorial", "ultra-realistic and minimalist images post please for marketing and social media post", True)])
def test_when_a_graphic_is_made(look, about, want):
    assert PS.wants_graphic(look, about) is want


def test_logo_words():
    assert PS.wants_logo("use perfect logo") is True and PS.wants_logo("remove the logo") is False and PS.wants_logo("make it brighter") is None


def test_exact_shape_and_edit_address():
    assert PS.exact_size("gpt-image-2.6-sunburst", "4:5") == "1024x1280" and PS.exact_size("gpt-image-1", "4:5") == ""
    assert PS._size_for(_png(), "gpt-image-2.5-flare") == "1024x1280"
    w, h = map(int, PS._size_for(_png(1200, 700), "gpt-image-2.5-flare").split("x"))
    assert w % 16 == h % 16 == 0 and abs(w / h - 1200 / 700) < 0.03
    assert PS.edits_url("openai", "") == "https://api.openai.com/v1/images/edits"
    assert PS.edits_url("custom", "https://x.test/v1/images/generations") == "https://x.test/v1/images/edits"
    assert PS.edits_url("custom", "https://x.test/v1/image") == "https://x.test/v1/images/edits"


def test_changes_are_remembered_shortly():
    p = "A cafe."
    for c in ("one", "two", "three", "four"):
        p = PS.prompt_after(p, c)
    assert "one" not in p and p.endswith("Change requested: four.") and P.alt_from_prompt(p).startswith("A cafe")


async def _sent(monkeypatch, model, coro):
    seen = {}

    class Reply:
        status_code, text = 200, ""

        def json(self):
            return {"data": [{"b64_json": base64.b64encode(_png()).decode()}]}

    class Client:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def post(self, url, **kw):
            seen.update(url=url, **kw)
            return Reply()

    async def creds(**_kw):
        return {"provider": "openai", "api_key": "k", "model": model, "base_url": ""}

    async def prefs(*_a, **_k):
        return {"provider": "openai", "model": model}

    async def run(_db, _kind, attempt, **_k):
        return await attempt("main")

    monkeypatch.setattr("httpx.AsyncClient", Client)
    monkeypatch.setattr(P, "resolve_image_credentials", creds)
    monkeypatch.setattr("app.api.scheduler._resolve_image_prefs", prefs)
    monkeypatch.setattr("app.services.platform_ai.run_with_backup", run)
    res = await coro()
    return seen, res


async def test_an_edit_sends_the_picture_itself_and_only_the_change(monkeypatch):
    seen, res = await _sent(monkeypatch, "gpt-image-2.6-sunburst", lambda: PS.edit_picture(None, _png(), "make the headline blue"))
    assert seen["url"].endswith("/images/edits") and seen["files"][0][0] == "image[]" and seen["files"][0][1][1].startswith(b"\x89PNG")
    form = seen["data"]
    assert "make the headline blue" in form["prompt"] and P.NO_TEXT not in form["prompt"] and "Style:" not in form["prompt"] and form["size"] == "1024x1280"
    assert res["imageUrl"].startswith("data:image/png")


async def test_an_engine_that_cannot_edit_says_so(monkeypatch):
    with pytest.raises(PS.CannotEdit):
        await _sent(monkeypatch, "fal-ai/flux", lambda: PS.edit_picture(None, _png(), "x"))


@pytest.mark.parametrize("model,words", [("gpt-image-2.6-flare", True), ("dall-e-3", False)])
async def test_only_an_engine_that_can_spell_gets_the_words(monkeypatch, model, words):
    prompt = PS.graphic_prompt(DESIGN, PS.PHOTO_ART, NOTES)
    seen, _ = await _sent(monkeypatch, model, lambda: P._generate_image_with_provider(prompt, provider="openai", aspect_ratio="4:5"))
    assert (DESIGN["headline"] in seen["json"]["prompt"]) is words
    if words:
        assert seen["json"]["size"] == "1024x1280" and seen["json"]["prompt"].endswith(NOTES["room"])


def test_the_chat_knows_which_picture_is_selected():
    ws = {"focusPostId": "a", "focusPart": "picture", "posts": [{"id": "a", "channel": "linkedin", "headline": "Legal advice", "hasPicture": True}]}
    line = PC.focus_line(ws)
    assert "Legal advice" in line and "clicked its picture" in line and "It has a picture." in line
    assert PC.focus_line({**ws, "focusPostId": ""}) == "" and PC.focus_line(None) == ""


def test_the_chat_knows_the_post_at_the_front_of_the_carousel():
    posts = [{"id": "a", "channel": "linkedin", "headline": "Legal advice"}, {"id": "b", "channel": "x", "headline": "Tax help"}]
    one = PC.focus_line({"posts": posts, "frontPostIds": ["a"]})
    assert "Legal advice" in one and "mean it" in one and "Tax help" not in one
    assert "ask which one" in PC.focus_line({"posts": posts, "frontPostIds": ["a", "b"]})


def test_the_assistant_is_told_it_can_make_pictures():
    from app.api.plugin_assistant import SOCIAL

    assert "make_picture" in SOCIAL.handlers and "make_picture" in {t["function"]["name"] for t in SOCIAL.tools}
    assert "you CAN make and change post pictures" in SOCIAL.system


async def _post(db, pid="v2_a", **kw):
    from app.models.models import CompanyProfile, SocialPost
    from app.services import credits as K

    if not await db.get(CompanyProfile, "default"):
        db.add(CompanyProfile(id="default", name="FSB", pitch="Membership for small firms"))
        await K.add_credits(db, "scheduler", 50, source="grant")
    db.add(SocialPost(**{"id": pid, "title": "Legal advice for small firms", "copy": "Would you know who to call?", "channels": ["linkedin"], "status": "awaiting_approval",
                         "image_url": "/api/scheduler/media/0123456789abcdef.png", "image_prompt": "Scales on a desk.", **kw}))
    await db.commit()


async def _ask(db, ws, args, message="make the background lighter"):
    from app.services.assistant_engine import Turn

    t = Turn(db, message, None, ws)
    await PC.make_picture(t, args)
    return t


@pytest.mark.db
async def test_the_selected_post_is_changed_at_once_and_a_named_one_waits_for_the_button(db):
    await _post(db)
    t = await _ask(db, {"focusPostId": "v2_a"}, {"request": "lighter background", "action": "change"})
    assert t.proposals[0]["kind"] == "picture" and t.proposals[0]["params"] == {"post_id": "v2_a", "mode": "edit", "request": "lighter background", "auto": True}
    t = await _ask(db, {}, {"request": "lighter", "action": "change", "post": "legal advice post"})
    assert t.proposals[0]["params"]["auto"] is False and t.proposals[0]["params"]["post_id"] == "v2_a"
    t = await _ask(db, {}, {"request": "lighter", "action": "change"})
    assert not t.proposals and "plan_posts" in t.notes[0]
    t = await _ask(db, {"frontPostIds": ["v2_a"]}, {"request": "lighter", "action": "change"})
    assert t.proposals[0]["params"]["post_id"] == "v2_a" and t.proposals[0]["params"]["auto"] is False
    assert not (await _ask(db, {"frontPostIds": ["v2_a", "v2_b"]}, {"request": "lighter", "action": "change"})).proposals
    assert not (await _ask(db, {"frontPostIds": ["v2_a"]}, {"request": "legal image", "action": "new"}, "Create image. " + "Contract disputes. " * 20)).proposals


@pytest.mark.db
async def test_a_long_message_is_used_whole_and_a_live_post_is_left_alone(db):
    await _post(db)
    await _post(db, "v2_b", status="published")
    long = "Create image. " + "Contract disputes and supplier issues. " * 20
    t = await _ask(db, {"focusPostId": "v2_a"}, {"request": "legal image", "action": "new"}, long)
    assert t.proposals[0]["params"]["request"] == long.strip() and t.proposals[0]["params"]["mode"] == "new"
    assert not (await _ask(db, {"focusPostId": "v2_b"}, {"request": "x", "action": "change"})).proposals


@pytest.fixture
def studio(monkeypatch):
    seen = {"drawn": [], "edits": [], "can_edit": True}

    async def fetch(_url):
        return _png(), "image/png"

    async def edit(_db, source, change, **kw):
        if not seen["can_edit"]:
            raise PS.CannotEdit("no")
        seen["edits"].append((source, change, kw))
        return {"status": "ok", "imageUrl": "https://cdn.test/edited.png"}

    async def draw(_db, payload, prompt, **_kw):
        seen["drawn"].append((payload, prompt))
        return {"imageUrl": "https://cdn.test/new.png", "imagePrompt": prompt}

    async def write(**kw):
        seen["brief"] = kw
        return PS.graphic_prompt(DESIGN, PS.PHOTO_ART, NOTES)

    monkeypatch.setattr("app.services.social_publisher.fetch_image_bytes", fetch)
    monkeypatch.setattr(PS, "edit_picture", edit)
    monkeypatch.setattr("app.api.scheduler._image_with_backup", draw)
    monkeypatch.setattr("app.api.scheduler._host_image", lambda url, request: url)
    monkeypatch.setattr(PB, "write_picture_prompt", write)
    return seen


@pytest.mark.db
async def test_editing_changes_the_posts_own_picture(client, db, studio):
    await _post(db)
    res = (await client.post("/api/scheduler/generate-image", json={"postId": "v2_a", "mode": "edit", "change": "make it brighter"})).json()
    assert res["edited"] and res["imageUrl"].endswith("edited.png") and not studio["drawn"] and studio["edits"][0][1] == "make it brighter"
    assert res["imagePrompt"] == "Scales on a desk. Change requested: make it brighter."
    assert (await client.post("/api/scheduler/generate-image", json={"postId": "nope", "mode": "edit", "change": "x"})).status_code == 404


@pytest.mark.db
async def test_without_an_editing_engine_a_new_picture_follows_the_request(client, db, studio):
    await _post(db)
    studio["can_edit"] = False
    res = (await client.post("/api/scheduler/generate-image", json={"postId": "v2_a", "mode": "edit", "change": "make it brighter"})).json()
    assert not res["edited"] and res["imageUrl"].endswith("new.png") and studio["brief"]["picture_ask"].startswith("make it brighter")


@pytest.mark.db
async def test_a_new_picture_uses_their_words_and_avoids_the_old_scene(client, db, studio):
    await _post(db)
    res = (await client.post("/api/scheduler/generate-image", json={"postId": "v2_a", "mode": "new", "change": "ultra-realistic, use our logo"})).json()
    assert res["status"] == "ok" and studio["brief"]["recent"][0] == "Scales on a desk." and studio["brief"]["look"] == "post_graphic"
    assert studio["drawn"][0][0]["logo"] is True and res["altText"].startswith("Graphic with the headline")


@pytest.mark.db
async def test_the_brief_designs_a_graphic_with_the_brand_and_room_for_the_logo(db, monkeypatch):
    from app.services import brand_kit as BK

    seen = {}

    async def resolve(_db, payload=None, slot="main"):
        return {"error": "", "api_key": "k", "provider": "p", "model": "m", "base_url": ""}

    async def llm(**kw):
        seen.update(kw)
        return {"success": True, "reply": json.dumps(DESIGN)}

    async def no_kb(_db, _text):
        return ""

    monkeypatch.setattr("app.api.scheduler._resolve_text_ai", resolve)
    monkeypatch.setattr("app.services.llm_gateway.call_open_chat_llm", llm)
    monkeypatch.setattr("app.services.generation_queue._knowledge", no_kb)
    await _post(db)
    row = await BK._row(db)
    row.data = {"brandKit": {"enabled": True, "template": "footer", "logoUrl": "/api/scheduler/media/aaaaaaaaaaaaaaaa.png", "logoPosition": "top_left", "colours": {"primary": "#00857A"}}}
    await db.commit()
    prompt = await PB.write_picture_prompt(headline="Legal advice", caption="Would you know who to call?", channel="linkedin", recent=["A person at a desk"])
    assert PS.is_graphic(prompt) and "#00857A" in prompt and "top left area" in prompt and "bottom 12%" in prompt
    assert seen["system_prompt"] == PB.GRAPHIC_SYSTEM and "RECENT PICTURES:\n- A person at a desk" in seen["messages"][0]["content"]
