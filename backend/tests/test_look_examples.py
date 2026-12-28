"""Example pictures for the ready-made looks: drawn once, shared by every company, never retried in a loop."""
import io

import pytest
from PIL import Image

from app.services import look_examples as LE
from app.services import media_store as MS
from app.services.post_writer import IMAGE_STYLES


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(MS, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(LE, "_task", None)
    return tmp_path


async def test_draws_each_look_once_as_the_platform(folder, monkeypatch):
    from app.core.platform import platform_org_id
    from app.core.tenancy import current_org

    drawn = []

    async def draw(look):
        drawn.append((look, current_org()))
        return b"x" * 300

    monkeypatch.setattr(LE, "_draw", draw)
    assert LE.ready() == {}
    LE.start_if_needed()
    LE.start_if_needed()  # a second visitor while they are being made
    await LE._task
    assert drawn == [(k, platform_org_id()) for k in IMAGE_STYLES]
    assert set(LE.ready()) == set(IMAGE_STYLES)
    assert all(MS.safe_media_path(u.split("?")[0].rsplit("/", 1)[1]) for u in LE.ready().values())
    LE.start_if_needed()
    assert len(drawn) == len(IMAGE_STYLES)


async def test_a_failure_waits_before_trying_again(folder, monkeypatch):
    calls = []

    async def draw(look):
        calls.append(look)
        raise RuntimeError("no key")

    monkeypatch.setattr(LE, "_draw", draw)
    LE.start_if_needed()
    await LE._task
    LE.start_if_needed()
    assert len(calls) == 1 and LE.ready() == {}
    monkeypatch.setattr(LE, "RETRY_AFTER", -1)
    LE.start_if_needed()
    await LE._task
    assert len(calls) == 2


def test_pictures_are_made_small():
    buf = io.BytesIO()
    Image.new("RGBA", (1600, 1600), (10, 120, 90, 255)).save(buf, "PNG")
    with Image.open(io.BytesIO(LE.small_jpeg(buf.getvalue()))) as im:
        assert im.format == "JPEG" and max(im.size) == 900
