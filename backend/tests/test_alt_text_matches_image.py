import asyncio
from types import SimpleNamespace

from app.services import generation_queue as GQ
from app.services import post_writer as PW


def _prompt(scene, brand="Aivhub"):
    return PW.linkedin_image_prompt({"image_prompt": scene}, "topic", brand)


def test_alt_describes_the_drawn_scene_without_prompt_boilerplate():
    alt = PW.alt_from_prompt(_prompt("Photorealistic 35mm shot of a woman at a wooden desk typing on a laptop, soft morning light, "
                                     "shallow depth of field. Warm muted tones."))
    assert alt == "A woman at a wooden desk typing on a laptop, soft morning light"


def test_alt_keeps_redraw_changes():
    p = _prompt("A man in a cafe") + " Change requested: make it night time. " + PW.REDRAW_GUARD + " Change requested: add a dog."
    assert PW.alt_from_prompt(p) == "A man in a cafe. Changed on request: make it night time and add a dog"


def test_alt_fits_linkedin_limit_and_handles_empty():
    alt = PW.alt_from_prompt("word " * 300)
    assert len(alt) <= PW.ALT_MAX and alt.endswith("…")
    assert PW.alt_from_prompt("") == ""


class _Session:
    def __init__(self, posts):
        self.posts = posts

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, *a, **k):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self.posts))

    async def commit(self):
        pass


def _run_apply(monkeypatch, skip_image):
    post = SimpleNamespace(status="draft", title="t", copy="c", image_prompt="old prompt", alt_text="Own picture description",
                           hashtags=[], edited_by_user=True)
    monkeypatch.setattr(GQ, "AsyncSessionLocal", lambda: _Session([post]))
    monkeypatch.setattr(GQ, "content_of", lambda p: {})

    async def _no_version(*a, **k):
        return False

    monkeypatch.setattr(GQ, "record_version", _no_version)
    pkg = {"copy": "new", "image_prompt": "A tidy desk with a mug of tea", "alt_text": "Something the writer made up"}
    job = {"post_ids": ["p1"], "plan": "plan", "headline": "h", "skip_image": skip_image}
    asyncio.run(GQ._apply_text(job, pkg, "Aivhub"))
    return post


def test_new_picture_gets_alt_from_its_prompt_not_the_writer(monkeypatch):
    post = _run_apply(monkeypatch, skip_image=False)
    assert post.alt_text == "A tidy desk with a mug of tea"


def test_no_new_picture_keeps_existing_alt(monkeypatch):
    post = _run_apply(monkeypatch, skip_image=True)
    assert post.alt_text == "Own picture description"
    assert post.image_prompt == "old prompt"
