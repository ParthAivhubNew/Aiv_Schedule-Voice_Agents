"""One real picture per ready-made look, drawn once with Outreach's own picture AI and shown to every company."""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import time
from pathlib import Path
from typing import Dict, List, Optional

from app.services import media_store as MS
from app.services.post_writer import IMAGE_STYLES

logger = logging.getLogger("look_examples")

SCENE = "A florist tying a small bouquet at the wooden workbench of a little flower shop, buckets of fresh flowers around them"
RETRY_AFTER = 6 * 3600
_task: Optional[asyncio.Task] = None


def _path(look: str) -> Path:
    return MS.MEDIA_DIR / (hashlib.md5(f"look-example-1:{look}".encode()).hexdigest() + ".jpg")


def ready() -> Dict[str, str]:
    return {k: f"{MS.MEDIA_URL_PREFIX}/{_path(k).name}?v={int(_path(k).stat().st_mtime)}" for k in IMAGE_STYLES if _path(k).is_file()}


def missing() -> List[str]:
    return [k for k in IMAGE_STYLES if not _path(k).is_file()]


def _claim() -> bool:
    """True for one server process at a time. A failed run keeps its claim, so a broken picture AI is not asked again for a while."""
    lock = MS.MEDIA_DIR / "look-examples.lock"
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime > RETRY_AFTER:
            lock.unlink()
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
        return True
    except OSError:
        return False


def small_jpeg(raw: bytes) -> bytes:
    from PIL import Image

    from app.services.post_writer import _flatten_rgb

    with Image.open(io.BytesIO(raw)) as im:
        im = _flatten_rgb(im)
        im.thumbnail((900, 900))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=84, optimize=True)
    return out.getvalue()


async def _draw(look: str) -> bytes:
    from app.api.scheduler import _image_with_backup
    from app.database import AsyncSessionLocal
    from app.services.generation_queue import IMAGE_SLOTS, IMAGE_TIMEOUT_SECS
    from app.services.social_publisher import fetch_image_bytes

    async with AsyncSessionLocal() as db:
        async with IMAGE_SLOTS.slot():
            img = await asyncio.wait_for(
                _image_with_backup(db, {"style": look, "aspect_ratio": "1:1", "quality": "standard", "logo": False}, SCENE, width=1080, height=1080),
                timeout=IMAGE_TIMEOUT_SECS)
        await db.commit()
    raw, _ = await fetch_image_bytes(img.get("imageUrl"))
    if not raw:
        raise RuntimeError("the picture AI returned no picture")
    return await asyncio.to_thread(small_jpeg, raw)


async def _make_all() -> None:
    from app.core.platform import platform_org_id
    from app.core.tenancy import org_scope

    with org_scope(platform_org_id()):  # Outreach's own cost, never a client's credits
        for look in missing():
            try:
                raw = await _draw(look)
            except Exception as err:
                logger.warning("example picture for %s was not made, trying again later: %s", look, err)
                return
            tmp = _path(look).with_suffix(".part")
            tmp.write_bytes(raw)
            tmp.replace(_path(look))
    (MS.MEDIA_DIR / "look-examples.lock").unlink(missing_ok=True)


def start_if_needed() -> None:
    global _task
    if missing() and not (_task and not _task.done()) and _claim():
        _task = asyncio.create_task(_make_all())
