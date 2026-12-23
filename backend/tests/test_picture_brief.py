"""A post's picture is planned from the user's own words, the finished post and the business."""
import json

import pytest

from app.services import picture_brief as PB
from app.services.post_writer import NO_TEXT, alt_from_prompt

SCENE = "A baker slides a tray of sourdough loaves from a stone oven in a small village shop. Warm morning light falls on the counter."


def test_the_scene_keeps_the_no_text_rule_and_gives_a_plain_description():
    out = PB.build_prompt(json.dumps({"scene": SCENE + " No text or logos appear.", "words": ""}), "Acme", "a post about our new loaf")
    assert out.startswith(SCENE) and NO_TEXT in out and "Acme" in out and "logos appear" not in out
    assert alt_from_prompt(out) == "A baker slides a tray of sourdough loaves from a stone oven in a small village shop"


def test_words_go_on_the_picture_only_when_the_user_asked():
    reply = json.dumps({"scene": SCENE, "words": "20% off"})
    assert '"20% off"' in PB.build_prompt(reply, "", 'put the text "20% off" on the picture')
    assert "20% off" not in PB.build_prompt(reply, "", "a post about our new loaf")


def test_only_words_about_the_picture_set_its_look():
    ask = "Write our founder story for LinkedIn. Use a cinematic photo of the oven."
    assert PB.about_picture(ask) == "Use a cinematic photo of the oven."


@pytest.fixture
def drawn(monkeypatch):
    seen = {"briefs": [], "drawn": [], "reply": json.dumps({"scene": SCENE, "words": ""}), "url": "https://cdn.example.com/a.png"}

    async def resolve(db, payload=None, slot="main"):
        return {"error": "", "api_key": "k", "provider": "p", "model": "m", "base_url": ""}

    async def llm(**kw):
        seen["briefs"].append(kw["messages"][0]["content"])
        return {"success": bool(seen["reply"]), "reply": seen["reply"], "error": "" if seen["reply"] else "down"}

    async def draw(db, payload, prompt, **kw):
        seen["drawn"].append((payload, prompt))
        if not seen["url"]:
            raise RuntimeError("down")
        return {"imageUrl": seen["url"]}

    async def no_kb(db, text):
        return ""

    monkeypatch.setattr("app.api.scheduler._resolve_text_ai", resolve)
    monkeypatch.setattr("app.services.llm_gateway.call_open_chat_llm", llm)
    monkeypatch.setattr("app.api.scheduler._image_with_backup", draw)
    monkeypatch.setattr("app.api.scheduler._host_image", lambda url, request: url)
    monkeypatch.setattr("app.services.generation_queue._knowledge", no_kb)
    return seen


async def _queue(db, rows):
    from app.models.models import CompanyProfile, SocialGenJob, SocialPost
    from app.services import credits as K, generation_queue as Q

    if not await db.get(CompanyProfile, "default"):
        db.add(CompanyProfile(id="default", name="Acme Bakery", pitch="Village bakery", industry="Food"))
        await K.add_credits(db, "scheduler", 50, source="grant")
    for pid, group in rows:
        db.add(SocialPost(id=pid, title=f"Title {pid}", copy=f"Caption {pid}", channels=["linkedin"], status="awaiting_approval", image_prompt="writer prompt"))
        await db.flush()
        jid = (await Q.enqueue(db, [{"post_ids": [pid], "plan": f"Plan {pid}", "headline": pid, **group}]))[0]
        await db.flush()
        (await db.get(SocialGenJob, jid)).state = "image_queued"
    await db.commit()


async def _draw_all(db):
    from app.services import generation_queue as Q

    while jobs := await Q._claim("image_queued", "imaging", 1, text_batch=False):
        await Q._run_image(jobs[0])
    db.expire_all()


@pytest.mark.db
async def test_each_picture_is_planned_from_its_own_request_post_and_business(db, drawn):
    from app.models.models import SocialPost

    await _queue(db, [("a", {"ask": "Tell people about our sourdough"}), ("b", {"ask": "We open on Sundays now", "picture_ask": "show the shop door"})])
    await _draw_all(db)
    one, two = sorted(drawn["briefs"], key=lambda t: "Caption b" in t)
    assert all(x in one for x in ("Tell people about our sourdough", "Plan a", "Caption a", "Acme Bakery", "Food")) and "Sundays" not in one
    assert "We open on Sundays now" in two and "PICTURE INSTRUCTION:\nshow the shop door" in two
    post = await db.get(SocialPost, "a")
    assert post.image_url and post.image_prompt.startswith(SCENE) and post.alt_text.startswith("A baker slides")
    assert drawn["drawn"][0][0]["style"]


@pytest.mark.db
async def test_without_the_ai_the_picture_is_still_drawn_and_an_instruction_is_not_lost(db, drawn):
    drawn["reply"] = ""
    await _queue(db, [("a", {"ask": "x"}), ("b", {"picture_ask": "show the shop door"})])
    await _draw_all(db)
    assert sorted(p for _, p in drawn["drawn"]) == ["show the shop door", "writer prompt"]


@pytest.mark.db
async def test_a_retry_keeps_a_prompt_the_user_wrote_meanwhile(db, client, drawn):
    from app.models.models import SocialPost

    drawn["url"] = ""
    await _queue(db, [("a", {"ask": "x"})])
    await _draw_all(db)
    post = await db.get(SocialPost, "a")
    assert post.gen_state == "failed" and post.image_prompt == "writer prompt"
    post.image_prompt = "my own prompt"
    await db.commit()
    drawn["url"] = "https://cdn.example.com/a.png"
    await client.post("/api/scheduler/generate/retry", json={"postIds": ["a"]})
    await _draw_all(db)
    assert drawn["drawn"][-1][1] == "my own prompt" and len(drawn["briefs"]) == 1
