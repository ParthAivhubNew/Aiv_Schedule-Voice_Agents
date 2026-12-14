import io
import pytest
from PIL import Image

from app.services import post_writer as PW


def test_scene_from_payload_preserves_short_user_prompt():
    out = PW.scene_from_payload({"imagePrompt": "Black Friday sale 50% off laptop banner"}, "Black Friday")
    assert "Black Friday sale 50% off laptop banner" in out


def test_flatten_rgb_turns_transparent_black_into_white():
    im = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    flat = PW._flatten_rgb(im)
    assert flat.mode == "RGB"
    assert flat.getpixel((0, 0)) == (255, 255, 255)


def test_is_blank_or_black_image_detects_black_and_allows_real_image():
    black_buf = io.BytesIO()
    Image.new("RGB", (64, 64), (0, 0, 0)).save(black_buf, "JPEG")
    assert PW._is_blank_or_black_image(black_buf.getvalue()) is True

    real_im = Image.new("RGB", (64, 64), (240, 240, 240))
    for x in range(32):
        for y in range(64):
            real_im.putpixel((x, y), (12, 140, 125))
    real_buf = io.BytesIO()
    real_im.save(real_buf, "JPEG")
    assert PW._is_blank_or_black_image(real_buf.getvalue()) is False


@pytest.mark.asyncio
async def test_generate_image_retries_when_black_then_succeeds(monkeypatch):
    black_buf = io.BytesIO()
    Image.new("RGB", (64, 64), (0, 0, 0)).save(black_buf, "JPEG")
    good_im = Image.new("RGB", (64, 64), (255, 255, 255))
    for x in range(32):
        for y in range(64):
            good_im.putpixel((x, y), (12, 140, 125))
    good_buf = io.BytesIO()
    good_im.save(good_buf, "JPEG")

    calls = {"n": 0}

    async def fake_gen(prompt, **_kw):
        calls["n"] += 1
        return {"status": "ok", "imageUrl": f"mem://img-{calls['n']}", "provider": "pollinations"}

    async def fake_fetch(url):
        return (black_buf.getvalue() if url.endswith("1") else good_buf.getvalue()), "image/jpeg"

    monkeypatch.setattr(PW, "_generate_image_with_provider", fake_gen)
    monkeypatch.setattr("app.services.social_publisher.fetch_image_bytes", fake_fetch)

    res = await PW.generate_image_with_provider(prompt="Black Friday sale", aspect_ratio="1:1")
    assert calls["n"] == 2
    assert res["status"] == "ok"
    assert res["imageUrl"] == "mem://img-2"


@pytest.mark.asyncio
async def test_pollinations_returns_error_when_fetch_fails(monkeypatch):
    async def fake_fetch(_url):
        return None, "image/png"

    monkeypatch.setattr("app.services.social_publisher.fetch_image_bytes", fake_fetch)
    res = await PW._generate_image_with_provider(prompt="Black Friday sale", provider="pollinations")
    assert res["status"] == "error"
    assert res["imageUrl"] is None
