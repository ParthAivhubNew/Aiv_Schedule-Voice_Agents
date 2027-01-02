"""Finished post graphics (headline, short points, photo, brand colours) and changes made to a picture that already exists.

The real logo and footer bar are put on afterwards by the brand kit or logo overlay, so every prompt here keeps that spot empty."""
from __future__ import annotations

import io
import logging
import math
import re
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger("picture_studio")

GRAPHIC = "post_graphic"  # the look's id in the picture settings
MARK = "Style: finished social media graphic"  # what a graphic's prompt says after its scene
GPT_PROMPT_MAX = 12000
_GPT = re.compile(r"(?i)gpt-image-(\d+)")
_SIZES = {"4:5": "1024x1280", "9:16": "1008x1792", "16:9": "1536x864", "1:1": "1024x1024"}
_RATIOS = {"4:5": 4 / 5, "9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0}

_PHOTO_ONLY = re.compile(r"(?i)\b(?:no|without)\s+(?:any\s+)?(?:text|words?|writing|lettering)\b|\b(?:just|only)\s+an?\s+(?:plain\s+)?(?:photo|picture|image)\b|\b(?:photo|picture|image)\s+only\b|\bplain photo\b")
_WANTS_GRAPHIC = re.compile(r"(?i)\binfographic|\bposter\b|\bflyer\b|\bgraphics?\b|\bbanner\b|\badvert|\bmarketing\b|\bheadline\b|\btagline\b|\bsocial\s+media\s+(?:post|image|picture)|\b(?:image|picture)s?\s+post\b|\bwith\s+(?:the\s+)?(?:text|words)\b")
_LOGO = re.compile(r"(?i)\blogo\b")
_NO_LOGO = re.compile(r"(?i)\b(?:no|without|remove|drop|delete|hide)\b[^.\n]{0,20}\blogo\b")
_CHANGE_TAIL = " Change requested: "
_OWN_PHOTOS = " Where the supplied photos go: "
MAX_PHOTOS = 10
_EMAIL = re.compile(r"[^\s,;<>()|]+@[^\s,;<>()|]+\.\w+")


class CannotEdit(RuntimeError):
    """The picture AI in use can only draw new pictures."""


class PhotoProblem(RuntimeError):
    """A supplied photo cannot be used. The message is shown to the person as it is."""


NO_PHOTO_AI = "The picture AI in use can't put your own photo into a picture, so nothing was drawn. Ask an admin to choose a picture AI that can edit pictures, or ask for the picture without your photo."


def gpt_version(model: str) -> int:
    m = _GPT.search(model or "")
    return int(m.group(1)) if m else 0


def exact_size(model: str, aspect_ratio: str) -> str:
    """The post's exact shape, so nothing is cut off a finished design; "" for models that only draw a few fixed sizes."""
    return _SIZES.get(aspect_ratio, "") if gpt_version(model) >= 2 else ""


def is_graphic(prompt: str) -> bool:
    return MARK in (prompt or "")


def photo_from(prompt: str) -> str:
    """The same scene without the design, for a picture AI that cannot spell."""
    from app.services.post_writer import COMPOSITION, NO_TEXT

    return f"{prompt.split(MARK)[0].strip().rstrip('.')}. {COMPOSITION} {NO_TEXT}"


def wants_graphic(look: str, about: str) -> bool:
    """A finished graphic when that is the company's look or what the person asked for, unless they asked for a picture without words."""
    if _PHOTO_ONLY.search(about or ""):
        return False
    return look == GRAPHIC or bool(_WANTS_GRAPHIC.search(about or ""))


def wants_logo(said: str) -> Optional[bool]:
    if _NO_LOGO.search(said or ""):
        return False
    return True if _LOGO.search(said or "") else None


async def brand_notes(db, channel: str = "", logo_asked: Optional[bool] = None) -> Dict[str, str]:
    """{"room": what to leave empty for the logo and bar, "colours": the palette sentence}."""
    from app.api.scheduler import _logo_settings
    from app.services import brand_kit as BK

    kit = await BK.load(db)
    never = "Do not draw any logo, brand mark or company name as a logo."
    spots: List[str] = []
    if kit.get("enabled"):
        own = BK.kit_for(kit, None, channel)
        bar = {"footer": "bottom", "frame": "bottom", "banner": "top"}.get(own.get("template") or "")
        if bar:
            spots.append(f"the {bar} 12% of the picture, full width")
        if own.get("logoUrl"):
            at = own.get("logoAt")
            if at:
                third = lambda v, names: names[0] if v < 34 else names[1] if v < 67 else names[2]  # noqa: E731
                where, size = f"{third(at['y'], ('top', 'middle', 'bottom'))} {third(at['x'], ('left', 'centre', 'right'))}", at["size"]
            else:
                where, size = own["logoPosition"].replace("_", " "), own["logoSize"]
            spots.append(f"the {where} area, about {int(size) + 8}% of the width and 15% of the height")
    else:
        s = await _logo_settings(db)
        if (s["on"] if logo_asked is None else logo_asked) and (s["url"] or kit.get("logoUrl")):
            where = s["corner"].replace("_", " ") if s["url"] else "top left"
            spots.append(f"the {where} area, about {s['size'] + 8}% of the width and 15% of the height")
    room = f"Leave {' and '.join(spots)} as calm, plain background with no words or objects: the real logo and brand bar are added there later. {never}" if spots else never
    colours = ""
    if kit.get("enabled") or kit.get("useInPictures"):
        row = await BK._row(db)
        if isinstance((row.data or {}).get("brandKit"), dict):  # without a saved kit the colours are ours, not the company's
            c = kit["colours"]
            colours = f"Colour palette: {c['primary']} for the headline and main accents, {c['accent']} and {c['accent2']} for small highlights, white and very light neutrals behind."
    return {"room": room, "colours": colours}


async def recent_pictures(db, skip: Optional[List[str]] = None, shown: str = "") -> List[str]:
    """What this company's latest pictures show, one line each, including ones planned but still being drawn. `shown`: one to put first."""
    from datetime import datetime, timedelta

    from sqlalchemy.future import select

    from app.models.models import SocialGenJob, SocialPost

    skip = skip or []
    drawn = (await db.execute(select(SocialPost.image_prompt).where(SocialPost.image_url.isnot(None), SocialPost.image_prompt.isnot(None), SocialPost.id.notin_(skip))
                              .order_by(SocialPost.created_at.desc()).limit(8))).scalars().all()
    jobs = (await db.execute(select(SocialGenJob).where(SocialGenJob.created_at >= datetime.utcnow() - timedelta(hours=1))
                             .order_by(SocialGenJob.created_at.desc()).limit(20))).scalars().all()
    planned = [(j.options or {}).get("picture_prompt") for j in jobs if not set(j.post_ids or []) & set(skip)]
    lines = [re.sub(r"\s+", " ", str(p).split(MARK)[0]).strip()[:200] for p in (shown, *planned, *drawn) if p]
    return list(dict.fromkeys(x for x in lines if x))[:12]


def photo_ids(raw: Any) -> List[str]:
    """Library ids of supplied photos, from a list of ids or of {id}."""
    ids = [str(x.get("id") if isinstance(x, dict) else x or "") for x in (raw if isinstance(raw, list) else [])]
    return [i for i in dict.fromkeys(ids) if re.fullmatch(r"med_\w{1,40}", i)][:MAX_PHOTOS]


async def own_photos(db, ids: List[str]) -> List[bytes]:
    """The files behind photos the person supplied, in their order. Only this company's library is read."""
    from sqlalchemy.future import select

    from app.models.models import SocialMedia
    from app.services.media_store import local_media_bytes

    ids = photo_ids(ids)
    if not ids:
        return []
    rows = {m.id: m for m in (await db.execute(select(SocialMedia).where(SocialMedia.id.in_(ids)))).scalars().all()}
    out = []
    for i in ids:
        raw = local_media_bytes(rows[i].url)[0] if i in rows and (rows[i].kind or "image") == "image" else None
        if not raw:
            raise PhotoProblem("A photo you attached is no longer in the media library. Upload it again.")
        out.append(raw)
    return out


_DROP_PHOTO = re.compile(r"(?i)\b(?:no|without|remove|drop|delete|lose|take out|leave out|get rid of)\s+(?:(?:the|my|our|his|her|their|that|this|any|a|an|own|uploaded|supplied|profile|\w+['’]s)\s+){0,3}"
                         r"(?:photos?|headshot|portrait|person|man|woman|face|him|her|them)\b(?!\s+(?:background|backdrop|border|frame|credit))")


def drops_photo(said: str) -> bool:
    """They asked for their own photo to be left out. In a long text, which is mostly the post itself, only words for a photo count."""
    found = [m.group(0).lower() for m in _DROP_PHOTO.finditer(said or "")]
    return bool(found) if len(said or "") <= 200 else any(re.search(r"photos?$|headshot$|portrait$", x) for x in found)


def swaps_photo(said: str) -> bool:
    """A newly attached photo takes the place of the one before it."""
    return bool(re.search(r"(?i)\b(?:replace|swap|switch|instead|change (?:the|my|his|her|their) (?:photo|headshot|portrait|picture))\b", said or ""))


async def photos_behind(db, image_url: Optional[str], post_ids: List[str], *, whole: bool = False) -> tuple:
    """(ids of the person's photos inside this post's picture that are still in the library, whether any is gone). With no picture yet
    (its drawing failed) they are the ones it was asked for with. whole: a picture they uploaded themselves counts as its own photo."""
    from sqlalchemy.future import select

    from app.models.models import SocialGenJob, SocialMedia
    from app.services.media_store import local_media_path
    from app.services.social_library import _relative

    if not image_url:
        jobs = (await db.execute(select(SocialGenJob.post_ids, SocialGenJob.options).order_by(SocialGenJob.created_at.desc()).limit(300))).all()
        ids = next((photo_ids((o or {}).get("own_photos")) for p, o in jobs if set(p or []) & set(post_ids)), [])
    else:
        row = (await db.execute(select(SocialMedia).where(SocialMedia.url == _relative(image_url)))).scalars().first() if local_media_path(image_url) else None
        ids = photo_ids(row.made_from) if row else []
        if row and not ids and whole and row.source == "upload" and (row.kind or "image") == "image":
            ids = [row.id]
    kept = {m.id for m in (await db.execute(select(SocialMedia).where(SocialMedia.id.in_(ids)))).scalars().all() if local_media_path(m.url)} if ids else set()
    return [i for i in ids if i in kept], len(kept) < len(ids)


def given_contact(value: Any, known: str) -> str:
    """The contact line, only when every email address and number in it was really given."""
    line = _words(value, 120)
    digits = re.sub(r"\D", "", known or "")
    emails_ok = all(e.lower() in (known or "").lower() for e in _EMAIL.findall(line))
    numbers_ok = all(re.sub(r"\D", "", n) in digits for n in re.findall(r"\+?\d[\d\s()-]{5,}", line))
    return line if emails_ok and numbers_ok else ""


_DROP_CONTACT = re.compile(r"(?i)\b(?:no|without|remove|drop|delete|take out|leave out|get rid of)\s+(?:(?:the|my|our|his|her|their|any|that)\s+){0,2}(?:e-?mails?|contact|phone|number|address)\b")


def contact_kept(prompt: str, said: str = "") -> str:
    """The contact details on a picture, for the next drawing of it, unless they asked to leave them out."""
    if _DROP_CONTACT.search(said or ""):
        return ""
    base, *changes = (prompt or "").split(_CHANGE_TAIL)
    for change in reversed(changes):
        if _DROP_CONTACT.search(change):
            return ""
        if found := _EMAIL.search(change):
            return found.group(0)
    line = re.search(r'Contact line[^"]*"([^"]+)"', base)
    return line.group(1) if line else ""


def without_photos(prompt: str) -> str:
    """A prompt without its note on supplied photos, for a drawing they are not sent with: the AI would invent them."""
    return re.sub(re.escape(_OWN_PHOTOS) + r".*?(?=" + re.escape(_CHANGE_TAIL) + r"|$)", "", prompt or "", flags=re.S)


def _photo_rule(first: int, count: int) -> str:
    which = f"Input image {first} is a real photo" if count == 1 else f"Input images {first} to {first + count - 1} are real photos"
    return (f"{which} supplied by the company and must appear in the result. Use the photo itself: the same person with the same face, hair, age, skin and clothes, or the same product or place, "
            "sharp and undistorted. Never redraw, beautify or replace it, and never invent another person in its place. Crop it neatly and give it clear space, covering no words.")


def _words(value: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"[\"“”]", "'", str(value or ""))).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")


LAYOUTS = {
    "side": "text in a clean column on the left half, the photo filling the right half and fading softly into the background",
    "top": "the photo across the top half, text below it on a clean light background",
    "full": "the photo fills the whole picture with a wide, naturally empty and softly lit area where the text sits",
    "card": "text at the top on a clean light background, the photo in a large rounded frame below",
}


def graphic_prompt(data: Dict[str, Any], art: str, notes: Dict[str, str], brand: str = "") -> str:
    """The prompt for one finished graphic, or "" when the AI gave no headline or scene to work with."""
    from app.services.picture_brief import clean_scene

    scene = clean_scene(data.get("scene"))[:800]
    headline = _words(data.get("headline"), 90)
    if len(scene) < 20 or len(headline) < 4:
        return ""
    text: List[str] = []
    if tag := _words(data.get("tag"), 40):
        text.append(f'Small label in a rounded tag above the headline: "{tag}"')
    text.append(f'Headline: "{headline}", large and bold')
    if intro := _words(data.get("intro"), 170):
        text.append(f'One short paragraph under it: "{intro}"')
    points = [(_words(p.get("text"), 48), _words(p.get("icon"), 30)) for p in (data.get("points") or [])[:4] if isinstance(p, dict)]
    points = [(t, i) for t, i in points if t]
    if len(points) >= 2:
        text.append("Short list, each line with its own small thin-line icon: " + "; ".join(f'"{t}"' + (f" ({i} icon)" if i else "") for t, i in points))
    callout = data.get("callout") if isinstance(data.get("callout"), dict) else {}
    if ctext := _words(callout.get("text"), 120):
        ctitle = _words(callout.get("title"), 30)
        text.append("Softly tinted rounded box near the bottom: " + (f'"{ctitle}" in bold, then ' if ctitle else "") + f'"{ctext}"')
    if contact := _words(data.get("contact"), 120):
        text.append(f'Contact line on its own row with clear space around it, large enough to read on a phone: "{contact}"')
    photo = _words(data.get("photo"), 240).rstrip(" .")
    layout = LAYOUTS.get(str(data.get("layout") or ""), LAYOUTS["side"])
    mood = _words(data.get("look"), 200).rstrip(" .")
    return " ".join(x for x in (
        f"{scene}.", f"{MARK}{f' for {brand}' if brand else ''}, as a senior brand designer would deliver it: bright, minimal, generous white space, clear hierarchy, one modern sans-serif typeface, everything aligned to one grid.",
        f"The scene above is {art}.", f"Mood: {mood}." if mood else "", f"Layout: {layout}.", ". ".join(text) + ".",
        "These are the only words in the picture, spelled exactly as given, sharp and easy to read on a phone; none of them on top of the subject. No other text, no made-up small print.",
        "Keep every word and object at least 9% away from the edges.",
        notes.get("colours") or "Colour palette: one calm accent colour that suits the topic, dark text, white and very light neutrals behind.",
        notes.get("room") or "") if x) + (f"{_OWN_PHOTOS}{photo}." if photo else "")


ART = {
    "minimalist_3d": "a refined soft 3D render in matte materials with gentle studio light",
    "modern_saas": "a polished flat illustration in a few harmonious colours",
    "cinematic": "a cinematic photograph with dramatic, motivated light",
    "neon_tech": "a dark, moody photograph with one or two glowing accents",
}
PHOTO_ART = "an ultra-realistic professional photograph in soft natural daylight, bright, clean and uncluttered, with true textures and shallow depth of field"


def art_for(style: str) -> str:
    from app.services.post_writer import CUSTOM_STYLE

    s = (style or "").strip()
    if s.startswith(CUSTOM_STYLE):
        return "drawn in this look: " + s[len(CUSTOM_STYLE):].strip().rstrip(".")
    return ART.get(s, PHOTO_ART)


def edit_prompt(change: str, room: str = "", photos: int = 0) -> str:
    ask = re.sub(r"\s+", " ", change or "").strip()[:3000]
    own = f"Input image 1 is the picture to change. {_photo_rule(2, photos)} " if photos else ""
    return (f"{own}Change only this in the picture: {ask.rstrip('.')}. Keep everything else exactly as it is: the layout, people, objects, light, colours, "
            f"and every other word, spelled the same and in the same place. The result must look finished and professional. {room}").strip()


def prompt_after(old: str, change: str) -> str:
    """The picture's description once changed: the original and its latest changes, short enough to store."""
    base, *asks = (old or "").split(_CHANGE_TAIL)
    asks = [*asks, re.sub(r"\s+", " ", change).strip(" .")[:300] + "."]
    return base[:2900].rstrip() + "".join(_CHANGE_TAIL + a for a in asks[-3:])


def edits_url(provider: str, base_url: str) -> str:
    url = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
    if "/images/generations" in url:
        return url.replace("/images/generations", "/images/edits")
    return url + ("s/edits" if url.endswith("/image") else "/images/edits")


def _size_for(raw: bytes, model: str) -> str:
    from PIL import Image

    with Image.open(io.BytesIO(raw)) as im:
        w, h = im.size
    ratio = min(max(w / max(h, 1), 0.34), 2.95)
    if gpt_version(model) < 2:
        return "1024x1536" if ratio < 0.9 else "1536x1024" if ratio > 1.1 else "1024x1024"
    for name, want in _RATIOS.items():
        if abs(ratio / want - 1) < 0.02:
            return _SIZES[name]
    width = max(round(math.sqrt(1_300_000 * ratio) / 16) * 16, 16)
    return f"{width}x{max(round(width / ratio / 16) * 16, 16)}"


def _as_png(raw: bytes) -> bytes:
    from PIL import Image, ImageOps

    from app.services.post_writer import _flatten_rgb

    with Image.open(io.BytesIO(raw)) as im:
        im = _flatten_rgb(ImageOps.exif_transpose(im))  # phone photos are stored sideways with a note to turn them
        im.thumbnail((2048, 2048))
        out = io.BytesIO()
        im.save(out, "PNG")
    return out.getvalue()


async def edit_picture(db, source: bytes, change: str, *, quality: str = "standard", room: str = "", photos: Optional[List[bytes]] = None) -> Dict[str, Any]:
    """The same picture with one change made, using any supplied photos. Raises CannotEdit when the AI in use can only draw new ones
    (PhotoProblem when photos were supplied), AIUnavailable when it failed."""
    photos = photos or []
    png = _as_png(source)
    try:
        return await _from_images(db, {}, [png, *map(_as_png, photos)], edit_prompt(change, room, len(photos)), lambda model, _prefs: _size_for(png, model), quality)
    except CannotEdit:
        if photos:
            raise PhotoProblem(NO_PHOTO_AI)
        raise


async def draw_with_photos(db, payload: Dict[str, Any], prompt: str, photos: List[bytes]) -> Dict[str, Any]:
    """A new picture with the supplied photos in it. Raises PhotoProblem when the AI in use cannot take photos."""
    from app.services.post_writer import finish_prompt, fit_to_shape

    look: Dict[str, Any] = {}

    def size(model: str, prefs: Dict[str, Any]) -> str:
        look.update(prefs)
        shape = prefs.get("aspect_ratio") or "4:5"
        return exact_size(model, shape) or ("1024x1536" if shape in ("4:5", "9:16") else "1536x1024" if shape == "16:9" else "1024x1024")

    base, _, where = prompt.partition(_OWN_PHOTOS)
    place = where.strip() or ("Choose the natural place: a portrait goes in a neat circle beside the contact line or the closing box; "
                              "a product, place or team photo is the main photo instead of the scene described.")

    def words(prefs: Dict[str, Any]) -> str:
        return f"{_photo_rule(1, len(photos))} {place} {finish_prompt(base, prefs.get('style') or '')}"[:GPT_PROMPT_MAX]

    try:
        img = await _from_images(db, payload, [_as_png(p) for p in photos], words, size, None)
    except CannotEdit:
        raise PhotoProblem(NO_PHOTO_AI)
    fitted = await fit_to_shape(img["imageUrl"], look.get("aspect_ratio") or "4:5")
    return {**img, **({"imageUrl": fitted} if fitted else {}), "imagePrompt": prompt}


async def _from_images(db, payload: Dict[str, Any], images: List[bytes], prompt: Any, size: Any, quality: Optional[str]) -> Dict[str, Any]:
    """One call to the picture AI that takes pictures in. `prompt` may be a function of the look; quality None follows the look too."""
    from app.api.scheduler import _resolve_image_prefs
    from app.services import platform_ai
    from app.services.post_writer import resolve_image_credentials

    async def able(slot: str) -> Optional[Dict[str, Any]]:
        p = await _resolve_image_prefs(db, payload, slot)
        creds = await resolve_image_credentials(db=db, provider=p["provider"], model=p["model"])
        ok = creds.get("provider") in ("openai", "custom") and gpt_version(creds.get("model") or "") and not creds.get("missing_key_for")
        return {**creds, "look": p} if ok else None

    if not await able("main"):
        raise CannotEdit("The picture AI in use cannot change an existing picture.")

    async def attempt(slot: str) -> Dict[str, Any]:
        creds = await able(slot)
        if not creds:
            raise platform_ai.AIUnavailable("The backup picture AI cannot change an existing picture.")
        model = creds["model"]
        look = creds["look"]
        form = {"model": model, "prompt": prompt(look) if callable(prompt) else prompt, "size": size(model, look)}
        if (quality or look.get("quality")) == "high":
            form["quality"] = "high"
        headers = {"Authorization": f"Bearer {creds['api_key'].strip()}"} if (creds.get("api_key") or "").strip() else {}
        async with httpx.AsyncClient(timeout=170.0) as client:
            res = await client.post(edits_url(creds["provider"], creds.get("base_url") or ""), headers=headers, data=form,
                                    files=[("image[]", (f"picture{i}.png", png, "image/png")) for i, png in enumerate(images, 1)])
        if res.status_code != 200:
            raise platform_ai.AIUnavailable(f"Picture change failed ({res.status_code}: {res.text[:240]})")
        row = (res.json().get("data") or [{}])[0]
        url = f"data:image/png;base64,{row['b64_json']}" if row.get("b64_json") else row.get("url")
        if not url:
            raise platform_ai.AIUnavailable("The picture AI returned no picture.")
        try:
            from app.services.ai_pricing import record_usage

            await record_usage(db, plugin="scheduler", kind="image", provider=creds["provider"], model=model, units=1.0)
        except Exception as err:
            logger.debug(f"[picture_studio] usage not recorded: {err}")
        return {"status": "ok", "imageUrl": url, "provider": creds["provider"], "model": model}

    return await platform_ai.run_with_backup(db, "image", attempt)
