import os
import re
import urllib.parse
import random
import json
import logging
from typing import Dict, Any, List, Optional
import httpx

logger = logging.getLogger("post_writer")

TOPIC_BANK = {
    "General": [
        {"title": "Company update", "angle": "Write from the company profile and the user's post plan.", "hook": ""}
    ]
}

def linkedin_craft_brief(company_name: str = "", company_pitch: str = "", company_context: str = "") -> str:
    brand = (company_name or "").strip()
    mention = (
        f"Mention {brand} once, naturally, only if it earns the sentence."
        if brand else
        "Do not invent a company name, website, or product. If no company facts were supplied, write educational content with no brand mention."
    )
    facts = "\n".join(x for x in (
        f"Company: {brand}" if brand else "",
        f"Offering: {company_pitch.strip()}" if (company_pitch or "").strip() else "",
        (company_context or "").strip(),
    ) if x)
    brand_visual = "No logos or wordmarks."
    return f"""You write high-engagement LinkedIn posts. Company facts below are the ONLY business details you may use. Never invent offerings, URLs, customers, or metrics.

{    facts or "No company profile supplied."}

{mention}
Write about the USER'S POST PLAN, grounded in this profile. Do not switch to a stock industry angle. Do not invent a different business.

Goal: reach, comments, brand awareness, site visits, qualified leads — or clear offer & CTA copy when the user's plan asks for a promotion, sale, or launch.

Mix: ~70% educational/insight, ~20% thought leadership, ~10% product.

ONE complete LinkedIn post:
- Strong 1–2 line hook that creates curiosity.
- Address the problem in the user's plan (or the company's real customer problem from the profile if the plan is thin).
- Explain how this company's actual offering helps — using only profile facts.
- One useful insight, framework, question, or practical takeaway.
- Short paragraphs for LinkedIn mobile.
- Human, knowledgeable, confident, conversational.
- Avoid generic corporate language.
- End with an engaging question that invites comments.
- 3–6 relevant hashtags (not stuffed into the body).
- 120–220 words for hook + body (exclude hashtags).

Image: ONE clear, concrete scene from THIS post that fits what this company actually does (its customers, place, product or work), not a generic office or tech scene. Describe the subject, setting, light and mood. The picture carries no words: no headline, captions, numbers, charts, screens or UI, because image models draw text badly. {brand_visual} No stock-photo handshakes or posed smiles, no icon collages, no robots unless the plan is about AI. Understandable in two seconds while scrolling.

Banned: delve, game-changer, revolutionary, synergy, leverage, unlock, in today's fast-paced world, slogan closers, fake statistics."""

# One coherent look per style (the post's scene comes first; this only sets how it is drawn).
IMAGE_STYLES = {
    "editorial": ("Style: natural editorial photograph, as a skilled photographer would shoot it for a good magazine. A candid moment caught mid-action, "
                  "nobody posing or looking at the camera. Soft directional daylight with real shadows, true-to-life colour, real skin, fabric and surface "
                  "texture, shallow depth of field. Not an illustration, not a 3D render, not a glossy stock photo."),
    "modern_saas": ("Style: polished magazine illustration, bold simplified shapes, one strong focal point, confident use of empty space, three or four "
                    "harmonious colours and a light paper grain. Not semi-realistic, not a cartoon, not generic stock vector art."),
    "minimalist_3d": "Style: refined 3D render, matte clay and soft plastic materials, large soft studio light, gentle contact shadows, few props, a plain backdrop and a restrained pastel palette.",
    "neon_tech": "Style: dark moody photograph lit by one or two glowing accent colours, deep clean shadows, crisp reflections, sleek and believable rather than science fiction.",
    "b2b_ad": "Style: award-quality graphic poster, one bold simple image, strong geometry, two or three high-contrast colours and lots of empty space.",
    "cinematic": "Style: cinematic film still, dramatic motivated light, layered depth, rich but natural colour grading, fine film grain. A real moment, not a posed one.",
}
IMAGE_STYLES["post_graphic"] = IMAGE_STYLES["editorial"]  # the design itself is written by picture_studio; this is the photo in it, and what is drawn when no design could be written
DEFAULT_STYLE = "editorial"
NO_TEXT = "No text, letters, numbers, captions, logos or watermarks anywhere in the image."
_WANTS_TEXT = re.compile(r"(?i)(\btext\b|\bwords?\b|\bsays\b|\bwritten\b|\blettering\b|\btypograph|\bheadline\b|\bcaption\b|\boverlay\b|\bfont\b|[\"“].{2,40}[\"”])")

ASPECT_RATIOS = {
    "1:1": (1080, 1080),
    "16:9": (1200, 675),
    "9:16": (720, 1280),
    "4:5": (1080, 1350)
}

# Ways to show an idea when the writer gave no scene of its own (industry-neutral on purpose).
IMAGE_SCENE_VARIANTS = [
    "a close, candid moment of someone at work on exactly this, natural light, the moment of getting it right",
    "one simple object that stands for the idea, placed on a clean surface with soft shadows and plenty of space around it",
    "a before-and-after told by one scene: the messy way on one side, the calm, sorted way on the other",
    "a small team mid-conversation around the problem, relaxed and real, seen from a natural eye-level angle",
    "a bright, uncluttered workplace that fits the business, with one clear focal point",
]


def pick_image_scene(topic: str) -> str:
    key = sum(ord(c) for c in (topic or "")) or 42
    return IMAGE_SCENE_VARIANTS[key % len(IMAGE_SCENE_VARIANTS)]


_SLOP_LINE = re.compile(
    r"(?im)^\s*(Not because\b.*|"
    r"The fix isn['’]t\b.*|"
    r"Most (?:ops |operations )?teams still\b.*|"
    r"Scattered data in\.\s*Real-time decisions out\.?|"
    r"The floor already moved\.?\s*The pack did not\.?|"
    r"That hour is not\b.*)\s*$"
)
_SLOP_INLINE = [
    re.compile(r"(?i)Not because they[^.!\n]*?(?:—|–|--)\s*because[^.!\n]*[.!]?", re.S),
    re.compile(r"(?i)The fix isn['’]t another[^.!\n]*[.!]?\s*It['’]s[^.!\n]*[.!]?", re.S),
    re.compile(r"(?i)Scattered data in\.\s*Real-time decisions out\.?", re.I),
    re.compile(r"(?i)The floor already moved\.?\s*The pack did not\.?", re.I),
    re.compile(r"(?i)That hour is not[^.!\n]*[.!]?\s*It is[^.!\n]*[.!]?", re.I),
    re.compile(r"(?i)(?:^|\n)Not [^.!\n]{8,70}[.!]\s*It(?:'s| is)[^.!\n]{8,80}[.!]", re.M),
]


def strip_ai_slop(text: str) -> str:
    """Kill slogan contrast lines models love. Keep the rest."""
    if not text:
        return text
    cleaned = text
    for pat in _SLOP_INLINE:
        cleaned = pat.sub("", cleaned)
    kept = []
    for line in cleaned.splitlines():
        if _SLOP_LINE.match(line):
            continue
        kept.append(line)
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned or text


def image_prompt_from_copy(caption: str, topic: str = "", company: str = "") -> str:
    scene = re.sub(r"\s+", " ", (caption or topic or "")).strip()[:220]
    if not scene:
        scene = "one clear idea from the user's post plan"
    return linkedin_image_prompt(
        {"imageConcept": scene, "imageHeadline": "One view. Better decisions."},
        topic or scene,
        company or "",
    )


def company_hashtag(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]", "", name or "")
    if len(slug) < 2:
        return ""
    return "#" + slug[:32]


def requested_hashtag_count(note: str) -> Optional[int]:
    t = str(note or "").strip()
    if not t:
        return None
    m = re.search(r"(\d{1,2})\s*hash", t, re.I)
    if m:
        return max(1, min(30, int(m.group(1))))
    if re.search(r"\b(more|extra|add|increase|lot of|lots of)\b.{0,28}\bhash|\bhash.{0,28}\b(more|extra)", t, re.I):
        return 12
    return None


def normalize_hashtags(raw, company: str = "", max_n: int = 6, pad: bool = True) -> List[str]:
    tags: List[str] = []
    if isinstance(raw, str):
        raw = [p for p in re.split(r"[\s,]+", raw) if p]
    for t in raw or []:
        t = str(t).strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + t.lstrip("#")
        if t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    brand = company_hashtag(company)
    if brand and brand.lower() not in [x.lower() for x in tags]:
        tags.append(brand)
    cap = max(1, min(30, int(max_n or 6)))
    # pad is kept for callers; we no longer add stock tags (#Analytics etc.) that fit only some industries.
    return tags[:cap]


def assemble_linkedin_post(payload: Dict[str, Any]) -> str:
    hook = strip_ai_slop(str(payload.get("hook") or "")).strip()
    body = strip_ai_slop(str(payload.get("copy") or payload.get("linkedin_copy") or "")).strip()
    if hook and body:
        head = hook[:48].lower()
        text = body if body.lower().startswith(head) else hook + "\n\n" + body
    else:
        text = body or hook
    text = re.sub(r"(?:\s*#\w+)+\s*$", "", text or "").strip()
    max_n = int(payload.get("_max_hashtags") or 6)
    pad = not payload.get("_no_pad_hashtags")
    tags = normalize_hashtags(
        payload.get("hashtags"),
        company=str(payload.get("_company") or ""),
        max_n=max_n,
        pad=pad,
    )
    tag_line = " ".join(tags)
    if tag_line and tag_line not in text:
        text = text.rstrip() + "\n\n" + tag_line
    return text.strip()


# What each network needs. LinkedIn uses linkedin_craft_brief; the others put their finished
# text in "channel_text" (see apply_channel).
CHANNEL_RULES = {
    "x": "X (Twitter): ONE complete post of at most 260 characters including at most 2 hashtags. One sharp idea, plain words, no thread, no link unless supplied. Put the finished post in channel_text.",
    "instagram": "Instagram: caption of 80-150 words. The first line must stop the scroll (it shows before 'more'). Short lines with blank lines between. Emojis only if they suit the brand voice. End with 8-15 specific hashtags. The image carries the post, so the image brief matters most. Put the finished caption (with hashtags) in channel_text.",
    "facebook": "Facebook: conversational, 60-120 words, like talking to a local customer or peer. End with a question or a clear next step. 0-3 hashtags. Put the finished post in channel_text.",
    "threads": "Threads: one short, conversational take under 450 characters. At most 1 hashtag. Put the finished post in channel_text.",
    "telegram": "Telegram channel: a clear update for people who chose to follow, 60-180 words. A short first line that says what it is about, "
                "then short paragraphs. Plain text only (no Markdown symbols), at most 2 emojis and 0-2 hashtags. If there is a picture "
                "keep it under 1,000 characters so it fits under the picture. Put the finished post in channel_text.",
    "reddit": "Reddit: write as a member of the community, not as a brand. Plain, honest and useful: share a specific experience, "
              "numbers or a lesson, or ask a real question; 80-250 words; short paragraphs (Markdown is fine). No hashtags, no emojis, "
              "no sales lines and no link unless supplied. The headline is the Reddit title (under 300 characters): a real question "
              "or a specific statement, never clickbait. Put the finished post body in channel_text.",
}
CHANNEL_LIMITS = {"x": 280, "threads": 500, "instagram": 2200, "facebook": 5000, "reddit": 40000, "telegram": 4096}


def norm_channel(channel: Any) -> str:
    ch = str(channel or "linkedin").strip().lower()
    return "x" if ch in ("twitter", "tweet") else ch


def channel_rules_for(channels: List[str]) -> str:
    rules = [CHANNEL_RULES[c] for c in dict.fromkeys(norm_channel(c) for c in channels) if c in CHANNEL_RULES]
    if not rules:
        return ""
    return "Channel rules (follow the rule for each post's channel; LinkedIn posts follow the LinkedIn brief above):\n- " + "\n- ".join(rules)


def looks_cut_off(text: str) -> bool:
    """True when a post stops in the middle of a sentence ("...prove before"). Hashtags and links may end it."""
    body = re.sub(r"(?:\s*#\w+)+\s*$", "", str(text or "")).strip()
    if not body:
        return False
    last = body.split()[-1]
    if last.lower().startswith(("http://", "https://", "www.")):
        return False
    return body[-1].isalnum() or body[-1] in ",;:-–—("


def trim_to_sentence(text: str) -> str:
    """Drop a trailing unfinished sentence so a cut-off post still ends cleanly."""
    t = str(text or "").rstrip()
    m = list(re.finditer(r"[.!?…][\"'”)]*(?=\s|$)", t))
    return t[: m[-1].end()].rstrip() if m else t


def fit_text(text: str, limit: int) -> str:
    """Shorten to the limit at a sentence or word end, never mid-word."""
    t = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    if len(t) <= limit:
        return t
    cut = t[: limit - 1]
    for mark in (". ", "! ", "? ", "\n"):
        i = cut.rfind(mark)
        if i >= limit * 0.6:
            return cut[: i + 1].strip()
    i = cut.rfind(" ")
    return (cut[:i] if i > 0 else cut).rstrip(" ,;:-") + "…"


def apply_channel(payload: Dict[str, Any], channel: str) -> Dict[str, Any]:
    """Give the post the right text for its network. LinkedIn keeps the assembled post."""
    ch = norm_channel(channel)
    if ch == "linkedin" or ch not in CHANNEL_LIMITS:
        return payload
    own = strip_ai_slop(str(payload.get("channel_text") or payload.get(f"{ch}_copy") or "")).strip()
    tags = list(payload.get("hashtags") or [])
    if ch == "x":
        base = own or str(payload.get("hook") or "") or str(payload.get("copy") or "")
        base = re.sub(r"(?:\s*#\w+)+\s*$", "", base).strip()
        text = fit_text(base, 280)
        for t in tags[:2]:
            if t.lower() not in text.lower() and len(text) + 1 + len(t) <= 280:
                text += " " + t
    elif own:
        text = fit_text(own, CHANNEL_LIMITS[ch])
    else:
        text = fit_text(assemble_linkedin_post(payload), CHANNEL_LIMITS[ch])
    payload[f"{ch}_copy"] = text
    payload["copy"] = text  # what the post card shows and edits
    payload["channel"] = ch
    return payload


_TEXT_ASKS = re.compile(
    r"(?i)[^.]*\b(headline|caption|typograph|overlay|wordmark|logo|font|lettering|words? on)[^.]*\.?")
# Sizes and "LinkedIn prompt" labels the writer adds; the scene around them is kept.
_SIZE_WORDS = re.compile(
    r"(?i)\b(production[- ]ready\s*)?(\d{1,2}:\d{1,2}|\d{3,4}\s*x\s*\d{3,4}|linkedin)\b(\s*(portrait|landscape|prompt|visual|post|image))*\s*:?")


def scene_from_payload(payload: Dict[str, Any], topic: str) -> str:
    """What the picture shows: respects the writer/user prompt; only strips size labels or unwanted text instructions when text was not requested."""
    raw = (payload.get("imagePrompt") or payload.get("image_prompt") or "").strip()
    concept = (payload.get("imageConcept") or payload.get("image_concept") or "").strip()
    scene = raw or concept
    if not _WANTS_TEXT.search(scene):
        scene = _TEXT_ASKS.sub(" ", scene)
    scene = _SIZE_WORDS.sub(" ", scene)
    scene = re.sub(r"\s+", " ", scene).strip(" .,")
    if not scene:
        scene = f"{(topic or concept or 'the idea of the post').strip().rstrip('.')}, shown as {pick_image_scene(topic or concept)}"
    return scene[:1800]


COMPOSITION = ("One clear subject, uncluttered background, room around the subject so it reads at a glance "
               "on a phone. Realistic proportions and hands, natural details.")
REDRAW_GUARD = "Keep the same people and place. No fake UI text, no invented logos."
ALT_MAX = 200  # LinkedIn keeps the first 200 characters of a picture description


def linkedin_image_prompt(payload: Dict[str, Any], topic: str, company: str) -> str:
    """The image prompt for a post: one concrete scene, composition that reads on a phone."""
    scene = scene_from_payload(payload, topic)
    brand = (company or "").strip()
    fit = f" It should feel right for {brand} and its customers." if brand else ""
    no_text = "" if _WANTS_TEXT.search(scene) else f" {NO_TEXT}"
    return f"{scene}.{fit} {COMPOSITION}{no_text}"


_FIT_LINE = re.compile(r"\s*It should feel right for [^.]*\.")
_CHANGE = re.compile(r"(?i)\s*Change requested:\s*")
_LOOK_LEAD = re.compile(r"(?i)^(an?\s+)?((ultra|hyper|photo)[- ]?realistic|cinematic|editorial|high[- ]quality|detailed|candid|professional|modern|clean|"
                        r"vector|flat|3d|minimal(ist)?|wide[- ]angle|close[- ]up|overhead|\d{2,3}\s*mm)(\s+|,\s*|-)")
_JARGON = re.compile(r"(?i)depth of field|bokeh|\b\d{2,3}\s*mm\b|\bf/\d|\b[48]k\b|lens|aperture|high detail|ultra detailed|sharp focus|rule of thirds")
_LOOK_NOUN = re.compile(r"(?i)^(an?\s+)?(photo(graph)?|shot|image|picture|illustration|render(ing)?|scene|portrait)\s+(of|showing)\s+")


def alt_from_prompt(prompt: str) -> str:
    """A plain picture description from the prompt the picture was drawn from, so the two always agree."""
    from app.services.picture_studio import MARK

    text = str(prompt or "")
    title = ""
    if MARK in text:
        said = re.search(r'Headline: "([^"]+)"', text)
        title = f"Graphic with the headline: {said.group(1)}. " if said else ""
        text = text.split(MARK)[0] + "".join(" Change requested: " + a for a in _CHANGE.split(text)[1:])
    for fixed in (COMPOSITION, NO_TEXT, REDRAW_GUARD):
        text = text.replace(fixed, " ")
    text, *asks = _CHANGE.split(text)
    change = " and ".join(a for a in (re.sub(r"\s+", " ", x).strip(" .,") for x in asks) if a)
    text = _FIT_LINE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" .,")
    for _ in range(4):
        before = text
        text = _LOOK_LEAD.sub("", text)
        text = _LOOK_NOUN.sub("", text)
        if text == before:
            break
    scene = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0].strip(" .,")
    scene = ", ".join(part for part in scene.split(", ") if not _JARGON.search(part)).strip(" .,")
    if change:
        scene = f"{scene}. Changed on request: {change}" if scene else change
    if not scene:
        return ""
    scene = title + scene[0].upper() + scene[1:]
    if len(scene) > ALT_MAX:
        scene = scene[:ALT_MAX - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return scene


CUSTOM_STYLE = "custom:"

# What a person writes in a post request or picture prompt, mapped to the picture settings.
_LOOK_WORDS = (
    ("editorial", r"photo(?:graph|realistic)?s?\b|realistic|real people|natural light|editorial"),
    ("minimalist_3d", r"\b3d\b|clay|render(?:ed)?\b"),
    ("cinematic", r"cinematic|film still|movie[- ]like"),
    ("b2b_ad", r"bold poster|poster|high contrast"),
    ("neon_tech", r"neon|dark and glowing|glowing|futuristic|cyberpunk"),
    ("modern_saas", r"illustration|illustrated|flat design|vector|cartoon"),
)
_SHAPE_WORDS = (
    ("9:16", r"9\s*:\s*16|\bstor(?:y|ies)\b|\breels?\b|\btiktok\b|vertical video|\btall\b"),
    ("16:9", r"16\s*:\s*9|\bwide\b|landscape|banner"),
    ("1:1", r"1\s*:\s*1|\bsquare\b"),
    ("4:5", r"4\s*:\s*5|\bportrait\b"),
)
_HIGH_QUALITY = re.compile(r"(?i)\b(high[- ](?:quality|res(?:olution)?)|hd|4k|ultra|sharp(?:er)?|highly detailed|best quality)\b")


def infer_image_prefs(text: str) -> Dict[str, str]:
    """The look, shape and quality a person asked for in their own words. Only what they said is returned."""
    t = text or ""
    out: Dict[str, str] = {}
    for key, pat in _LOOK_WORDS:
        if re.search(pat, t, re.I):
            out["style"] = key
            break
    for key, pat in _SHAPE_WORDS:
        if re.search(pat, t, re.I):
            out["aspect_ratio"] = key
            break
    if _HIGH_QUALITY.search(t):
        out["quality"] = "high"
    return out


def style_text(style: str) -> str:
    """The look to draw in: a preset, or the user's own words ("custom:<their description>")."""
    s = (style or "").strip()
    if s.startswith(CUSTOM_STYLE) and s[len(CUSTOM_STYLE):].strip():
        return "Style: " + s[len(CUSTOM_STYLE):].strip().rstrip(".") + "."
    return IMAGE_STYLES.get(s, IMAGE_STYLES[DEFAULT_STYLE])


def finish_prompt(prompt: str, style: str) -> str:
    """Add the chosen look and the no-text rule once, unless the prompt already has them (or asks for words)."""
    out = (prompt or "").strip().rstrip(".") + "."
    if "Style:" not in out:
        out = f"{style_text(style)} {out}"  # first: models weigh the start most, and some engines cut long prompts
    if NO_TEXT not in out and not _WANTS_TEXT.search(prompt or ""):
        out += " " + NO_TEXT
    return out


def _user_angle(topic: str, pitch: str = "") -> str:
    """Pull the human thought out of a post plan. Skip instruction chrome."""
    skip = re.compile(
        r"(?i)^(create a |post must|output format|company:|website:|core offering:|"
        r"goal$|goal:|target audience|generate one|content direction|image generation|"
        r"prefer topics|important$|use approximately|\*\*post title|\*\*hook|"
        r"\*\*linkedin|\*\*hashtags|\*\*image |increase linkedin|business owners|"
        r"70%|start with a strong|look premium|visual should|also cover|audience:|"
        r"craft:|mix:|image:|goal:)"
    )
    prefix = re.compile(
        r"(?i)^(angle for this post:|angle:|topic:|post plan:|thought:|headline:)\s*"
    )
    kept = []
    for raw in (topic or "").splitlines():
        ln = re.sub(r"^[\s\-*#]+", "", raw).strip().strip("*")
        ln = prefix.sub("", ln).strip()
        if not ln or len(ln) < 18:
            continue
        if skip.match(ln):
            continue
        kept.append(ln)
    if kept:
        prefer = [ln for ln in kept if re.match(r"(?i)^(why |how |what |hidden |dashboard|turning |ai \+|real-time|data |common |before |executive )", ln)]
        return (prefer[0] if prefer else kept[0])[:220]
    blob = prefix.sub("", re.sub(r"\s+", " ", (topic or "").strip()))
    if blob:
        return blob[:220]
    return (pitch or "what this company actually does for customers")[:220]


def _fallback_linkedin_package(topic: str, company: str, pitch: str = "") -> Dict[str, Any]:
    brand = (company or "").strip()
    offering = (pitch or "").strip()
    angle = _user_angle(topic, offering)
    who = brand or "this company"
    short_offer = (offering.split(",")[0] if offering else "").strip() or "the work in the company profile"
    hook = angle.rstrip(".")
    if hook:
        hook = hook[0].upper() + hook[1:]
    if hook and not hook.lower().startswith(("why ", "what ", "how ", "if ", "the ")):
        hook = f"{hook}."
    elif hook and hook.lower().startswith("why ") and not hook.endswith("?"):
        hook = hook + "?"
    product_line = (
        f"That is the work {who} is built for: {short_offer.lower()}, so the room looks at one picture instead of five files."
        if brand else
        f"A shared live view of {short_offer.lower()} beats another export."
    )
    extra_tags = []
    low = (angle + " " + (topic or "")).lower()
    if "excel" in low or "spreadsheet" in low:
        extra_tags += ["#Excel", "#DataAnalytics"]
    if "dashboard" in low or "analytics" in low or "intelligence" in low:
        extra_tags += ["#BusinessIntelligence"]
    copy = (
        f"{hook}\n\n"
        "The cost shows up in the room. Different versions of the same answer. "
        "A number that was right yesterday and fuzzy today. People debate the source instead of the next step.\n\n"
        f"{product_line} No brochure. Just a shorter path from the messy source to a decision you can defend.\n\n"
        "A useful test: if this workflow still needs a hero file or more than one person to assemble the pack, "
        "you are paying a hidden tax before any decision gets made. The meeting should start at the insight, not the hunt.\n\n"
        "What part of this still lives in a file only one person can explain?"
    )
    headline_words = [w for w in re.sub(r"[^A-Za-z0-9 ]+", " ", angle).split() if w][:8]
    chosen = {
        "postTitle": angle[:80],
        "hook": hook,
        "copy": copy,
        "hashtags": extra_tags or ["#Leadership", "#Operations"],
        "imageConcept": f"{angle}, shown as {pick_image_scene(angle)}, in a setting that fits {who}",
        "imageHeadline": " ".join(headline_words) or "One source of truth",
        "_company": brand,
    }
    chosen["hashtags"] = normalize_hashtags(chosen.get("hashtags"), company=brand)
    chosen["image_prompt"] = linkedin_image_prompt(chosen, topic, brand)
    chosen["imagePrompt"] = chosen["image_prompt"]
    chosen["cta"] = chosen["copy"].strip().split("\n")[-1]
    chosen["first_comment"] = "Curious how your team handles this today."
    chosen["alt_text"] = f"{chosen.get('imageHeadline')}: {chosen.get('imageConcept')}"
    chosen["recommended_time"] = "Tue 09:30"
    return chosen


def create_topic_image_prompt(title: str, angle: str = "", theme: str = "Operations", style: str = DEFAULT_STYLE) -> str:
    """An image prompt from a post title alone (redraws and posts drawn just before publishing)."""
    base_concept = title.replace("Why ", "").replace("How ", "").replace("?", "").strip()
    return linkedin_image_prompt({"imageConcept": f"{base_concept}, shown as {pick_image_scene(base_concept)}"}, base_concept, "")

def generate_image_url(prompt: str, style: str = DEFAULT_STYLE, width: int = 1200, height: int = 675, aspect_ratio: str = "16:9", **_kwargs) -> str:
    """Generates an instant high-resolution AI image URL using Pollinations FLUX/AI image service."""
    clean_prompt = prompt.strip()
    if not clean_prompt:
        clean_prompt = "Business intelligence dashboard analytics operations team"
    style_suffix = IMAGE_STYLES.get(style, "")
    full_prompt = f"{clean_prompt}, {style_suffix}".strip(", ")
    encoded = urllib.parse.quote(full_prompt, safe="")
    seed = random.randint(1000, 999999)
    
    if aspect_ratio in ASPECT_RATIOS:
        width, height = ASPECT_RATIOS[aspect_ratio]
        
    return f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&model=flux&nologo=true&seed={seed}"


def _image_provider_id(raw: Optional[str]) -> str:
    p = (raw or "").strip().lower()
    if not p or p == "auto":
        return ""
    if any(x in p for x in ("chatgpt", "gpt", "dall", "openai")):
        return "openai"
    if "stability" in p or "sdxl" in p:
        return "stability"
    if "fal" in p:
        return "fal"
    if "pollinations" in p or "flux" in p or p == "free":
        return "pollinations"
    # Any other named provider is an OpenAI-compatible custom endpoint.
    return "custom"


async def resolve_image_credentials(
    db: Any = None,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve the image engine from Outreach's own keys (the platform record only).

    An explicitly chosen provider is honoured: "pollinations" stays free even when a paid
    key is saved, and "openai"/"stability"/"fal" use that provider's saved IMAGE key (OpenAI
    may also reuse the saved OpenAI LLM key - same account). Only when no provider is chosen
    ("auto") does the first saved IMAGE connection, then OPENAI_API_KEY, win. A chosen engine
    without a key is reported as missing ("missing_key_for"); the free engine is never used
    in its place. Never sends an xAI voice key to an image API.
    """
    from app.config import settings
    from sqlalchemy.future import select
    from app.models.models import Connection
    from app.services.secret_box import reject_if_masked, config_get_secret

    prov = _image_provider_id(provider)
    key = reject_if_masked(api_key) or ""
    mod = (model or "").strip()
    burl = (base_url or "").strip()

    def _is_xai(k: str) -> bool:
        return (k or "").startswith("xai-")

    if _is_xai(key):
        key = ""

    if prov == "pollinations":
        return {"provider": "pollinations", "api_key": "", "model": mod if "flux" in mod.lower() else "", "base_url": ""}

    image_rows: List[Dict[str, Any]] = []
    openai_llm_key = ""
    if db is not None and not key:
        try:
            from app.core.platform import platform_org_id

            res = await db.execute(select(Connection).where(Connection.org_id == platform_org_id()))
            for c in res.scalars().all():
                cfg = c.config if isinstance(c.config, dict) else {}
                k = config_get_secret(cfg, "api_key", "apiKey")
                if _is_xai(k):
                    continue
                row_burl = (cfg.get("base_url") or cfg.get("baseUrl") or "").strip()
                group = str(c.group_name or "").upper()
                row_prov = _image_provider_id(cfg.get("provider") or c.name) or "custom"
                is_image_row = group.startswith("IMAGE") or (c.status == "connected" and "image" in str(c.name or "").lower())
                # Keyless rows only make sense for a self-hosted custom endpoint.
                if not k and not (is_image_row and row_prov == "custom" and row_burl):
                    continue
                if is_image_row:
                    image_rows.append({
                        "name": (c.name or "").strip().lower(),
                        "provider": row_prov,
                        "api_key": k,
                        "base_url": (cfg.get("base_url") or cfg.get("baseUrl") or "").strip(),
                        "model": (cfg.get("model") or "").strip(),
                        "connected": c.status == "connected",
                    })
                elif group == "LLM" and row_prov == "openai" and not openai_llm_key:
                    openai_llm_key = k
        except Exception as e:
            logger.warning(f"IMAGE connection lookup failed: {e}")

    if not key:
        if prov:
            # Exact saved name first, so two custom endpoints don't shadow each other.
            wanted = (provider or "").strip().lower()
            matches = [r for r in image_rows if r["name"] == wanted] or [r for r in image_rows if r["provider"] == prov]
        else:
            matches = [r for r in image_rows if r["connected"]] or image_rows
        row = matches[0] if matches else None
        if row:
            prov = prov or row["provider"]
            key = row["api_key"]
            burl = burl or row["base_url"]
            mod = mod or row["model"]
        elif prov == "openai" and openai_llm_key:
            key = openai_llm_key

    env_openai = (getattr(settings, "OPENAI_API_KEY", None) or os.environ.get("OPENAI_API_KEY") or "").strip()
    if _is_xai(env_openai):
        env_openai = ""
    if not key and prov in ("", "openai") and env_openai:
        prov, key = "openai", env_openai

    if prov == "custom" and not mod and "gpt-image" in (burl or "").lower():
        mod = "gpt-image-2.5-flare"
    env_img_mod = (os.getenv("OPENAI_IMAGE_MODEL") or os.getenv("IMAGE_MODEL") or "").strip()
    if prov == "openai":
        if not (mod and ("dall-e" in mod or "gpt-image" in mod)):
            mod = env_img_mod or "dall-e-3"
        burl = burl or "https://api.openai.com/v1"

    if prov and prov != "pollinations" and (key or (prov == "custom" and burl)):
        return {"provider": prov, "api_key": key, "model": mod, "base_url": burl}

    # The chosen engine (or, on automatic, any engine) has no key: report it, never swap engines.
    return {"provider": prov or "", "api_key": "", "model": mod, "base_url": burl, "missing_key_for": prov or "image"}


def _flatten_rgb(im):
    """Composite any alpha/transparency onto a white canvas before converting to RGB so transparent areas never turn black."""
    from PIL import Image

    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info) or getattr(im, "has_transparency_data", False):
        rgba = im.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.split()[3])
        return canvas
    return im.convert("RGB")


def _is_blank_or_black_image(raw: bytes) -> bool:
    """True when an image is solid black or near-uniform single-color (e.g. a safety-filtered or failed render)."""
    import io
    from PIL import Image, ImageStat

    if not raw:
        return True
    try:
        with Image.open(io.BytesIO(raw)) as im:
            thumb = _flatten_rgb(im)
            thumb.thumbnail((32, 32))
            stat = ImageStat.Stat(thumb)
            max_chan = max(high for _, high in stat.extrema)
            avg_std = sum(stat.stddev) / 3.0
            return max_chan < 16 or avg_std < 3.5
    except Exception:
        return True


async def fit_to_shape(image_url: str, aspect_ratio: str) -> Optional[str]:
    """Centre-crop a drawn picture to the post's exact shape (e.g. 4:5) when the engine returned another one.
    Returns a data URI, or None when the picture already fits or could not be read."""
    import base64
    import io

    from PIL import Image

    want = {"1:1": 1.0, "16:9": 16 / 9, "9:16": 9 / 16, "4:5": 4 / 5}.get(aspect_ratio)
    if not want:
        return None
    from app.services.social_publisher import fetch_image_bytes

    raw, _ = await fetch_image_bytes(image_url)
    if not raw:
        return None
    with Image.open(io.BytesIO(raw)) as im:
        im = _flatten_rgb(im)
        w, h = im.size
        if abs(w / h - want) < 0.02:
            return None
        if w / h > want:
            nw = int(round(h * want))
            box = ((w - nw) // 2, 0, (w - nw) // 2 + nw, h)
        else:
            nh = int(round(w / want))
            box = (0, (h - nh) // 2, w, (h - nh) // 2 + nh)
        out = io.BytesIO()
        im.crop(box).save(out, "JPEG", quality=92, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


async def generate_image_with_provider(
    prompt: str,
    provider: Optional[str] = "pollinations",
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    style: str = DEFAULT_STYLE,
    aspect_ratio: str = "16:9",
    width: Optional[int] = None,
    height: Optional[int] = None,
    db: Any = None,
    scope: str = "scheduler",
    quality: str = "standard",
) -> Dict[str, Any]:
    """Thin wrapper over _generate_image_with_provider: validates the rendered image is not blank/black
    (retrying once with brighter studio framing if needed) and logs real usage for paid renders."""
    from app.services.social_publisher import fetch_image_bytes

    result = await _generate_image_with_provider(
        prompt, provider=provider, api_key=api_key, model=model, base_url=base_url,
        style=style, aspect_ratio=aspect_ratio, width=width, height=height, db=db, quality=quality,
    )
    if result.get("status") == "ok" and result.get("imageUrl"):
        try:
            raw, _ = await fetch_image_bytes(result["imageUrl"])
            if raw and _is_blank_or_black_image(raw):
                logger.warning("[post_writer] Image render was solid black/blank; retrying with well-lit framing.")
                retry_prompt = f"{(prompt or '').rstrip('.')}. Well-lit, vivid, clearly visible subject."
                retry = await _generate_image_with_provider(
                    retry_prompt, provider=provider, api_key=api_key, model=model, base_url=base_url,
                    style=style, aspect_ratio=aspect_ratio, width=width, height=height, db=db, quality=quality,
                )
                if retry.get("status") == "ok" and retry.get("imageUrl"):
                    raw2, _ = await fetch_image_bytes(retry["imageUrl"])
                    if raw2 and not _is_blank_or_black_image(raw2):
                        result = retry
                    else:
                        return {**retry, "status": "error", "imageUrl": None,
                                "warning": "Image engine returned a blank/black frame. Please try again with a clearer visual description."}
                else:
                    return retry
        except Exception as err:
            logger.info(f"[post_writer] image blank check skipped: {err}")
        try:
            fitted = await fit_to_shape(result["imageUrl"], aspect_ratio)
            if fitted:
                result["imageUrl"] = fitted
        except Exception as err:
            logger.info(f"[post_writer] could not fit the image to {aspect_ratio}: {err}")
    if db is not None and result.get("status") == "ok" and (result.get("provider") or "") not in ("", "pollinations"):
        try:
            from app.services.ai_pricing import record_usage

            await record_usage(db, plugin=scope, kind="image", provider=result.get("provider") or "", model=result.get("model") or "", units=1.0)
        except Exception as err:
            logger.debug(f"[post_writer] image usage not recorded: {err}")
    return result


async def _generate_image_with_provider(
    prompt: str,
    provider: Optional[str] = "pollinations",
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    style: str = DEFAULT_STYLE,
    aspect_ratio: str = "16:9",
    width: Optional[int] = None,
    height: Optional[int] = None,
    db: Any = None,
    quality: str = "standard",
) -> Dict[str, Any]:
    """
    Renders an AI image using the saved ChatGPT/OpenAI key when present.
    Pollinations is only used when no paid image key exists.
    """
    creds = await resolve_image_credentials(
        db=db, provider=provider, api_key=api_key, model=model, base_url=base_url
    )
    prov = (creds.get("provider") or "pollinations").lower().strip()
    api_key = creds.get("api_key") or ""
    model = creds.get("model") or ""
    base_url = creds.get("base_url") or ""
    paid = prov in ("openai", "stability", "fal", "custom") and bool((api_key or "").strip() or (base_url or "").strip())

    from app.services.picture_studio import GPT_PROMPT_MAX, exact_size, gpt_version, is_graphic, photo_from

    if is_graphic(prompt) and not gpt_version(model):  # other engines cannot spell: they draw the scene without the words
        prompt = photo_from(prompt)
    clean_prompt = (prompt or "").strip() or create_topic_image_prompt("A calm, well-run small business")
    full_prompt = finish_prompt(clean_prompt, style)

    def_w, def_h = ASPECT_RATIOS.get(aspect_ratio, (1200, 675))
    w = int(width or def_w)
    h = int(height or def_h)
    fallback_warning = None
    if creds.get("missing_key_for"):
        return {
            "status": "error",
            "imageUrl": None,
            "imagePrompt": clean_prompt,
            "provider": prov,
            "model": model,
            "warning": f"No {creds['missing_key_for']} image key saved on the platform.",
            "fallback": False,
        }

    # 1. OpenAI, with the model chosen in the owner portal. Tall shapes are drawn tall and cut to the exact shape after.
    if ("openai" in prov or "dall" in prov) and api_key and api_key.strip():
        last_err = ""
        tall, wide = aspect_ratio in ("4:5", "9:16"), aspect_ratio == "16:9"
        target_url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/images/generations"
        headers = {
            "Authorization": f"Bearer {api_key.strip()}",
            "Content-Type": "application/json",
        }
        models_to_try = [model or "dall-e-3"]
        try:
            async with httpx.AsyncClient(timeout=170.0) as client:
                for target_model in models_to_try:
                    body = {"model": target_model, "prompt": full_prompt[:3900 if target_model.startswith("dall-e") else GPT_PROMPT_MAX], "n": 1}
                    # The two OpenAI image families name sizes and quality differently.
                    if target_model.startswith("dall-e"):
                        body.update({"size": "1024x1792" if tall else ("1792x1024" if wide else "1024x1024"),
                                     "response_format": "b64_json"})
                        if quality == "high":
                            body["quality"] = "hd"
                    else:
                        body["size"] = exact_size(target_model, aspect_ratio) or ("1024x1536" if tall else ("1536x1024" if wide else "1024x1024"))
                        if quality == "high":
                            body["quality"] = "high"
                    res = await client.post(target_url, headers=headers, json=body)
                    if res.status_code == 200:
                        row = (res.json().get("data") or [{}])[0]
                        img_url = row.get("url")
                        b64 = row.get("b64_json")
                        if b64:
                            img_url = f"data:image/png;base64,{b64}"
                        if img_url:
                            logger.info(f"OpenAI image generated via {target_model}")
                            return {
                                "status": "ok",
                                "imageUrl": img_url,
                                "imagePrompt": clean_prompt,
                                "provider": "openai",
                                "model": target_model,
                                "style": style,
                                "aspect_ratio": aspect_ratio,
                                "width": w,
                                "height": h,
                            }
                    last_err = f"{res.status_code}: {res.text[:240]}"
                    logger.warning(f"OpenAI image {target_model} failed {last_err}")
            fallback_warning = f"OpenAI image failed ({last_err})"
        except Exception as e:
            logger.warning(f"OpenAI image generation exception: {e}")
            fallback_warning = f"OpenAI image error ({e})"
    elif ("openai" in prov or "dall" in prov) and (not api_key or not api_key.strip()):
        fallback_warning = "No OpenAI image key saved on the platform."

    # 2. Stability AI (SDXL)
    elif ("stability" in prov or "sdxl" in prov) and api_key and api_key.strip():
        try:
            sd_w, sd_h = (1216, 832) if aspect_ratio == "16:9" else ((832, 1216) if aspect_ratio in ("4:5", "9:16") else (1024, 1024))
            target_url = (base_url or "https://api.stability.ai").rstrip("/") + "/v1/generation/stable-diffusion-xl-1024-v1-0/text-to-image"
            headers = {
                "Authorization": f"Bearer {api_key.strip()}",
                "Accept": "application/json",
                "Content-Type": "application/json"
            }
            body = {
                "text_prompts": [{"text": full_prompt[:1000], "weight": 1.0}],
                "cfg_scale": 7,
                "height": sd_h,
                "width": sd_w,
                "samples": 1,
                "steps": 50 if quality == "high" else 30
            }
            async with httpx.AsyncClient(timeout=40.0) as client:
                res = await client.post(target_url, headers=headers, json=body)
                if res.status_code == 200:
                    artifacts = res.json().get("artifacts", [])
                    if artifacts and "base64" in artifacts[0]:
                        b64_img = artifacts[0]["base64"]
                        data_uri = f"data:image/png;base64,{b64_img}"
                        return {
                            "status": "ok",
                            "imageUrl": data_uri,
                            "imagePrompt": clean_prompt,
                            "provider": "stability",
                            "model": model or "sdxl-1.0",
                            "style": style,
                            "aspect_ratio": aspect_ratio,
                            "width": sd_w,
                            "height": sd_h
                        }
                logger.warning(f"Stability AI generation returned {res.status_code}: {res.text[:200]}")
                fallback_warning = f"Stability AI returned {res.status_code}."
        except Exception as e:
            logger.warning(f"Stability AI image generation exception: {e}")
            fallback_warning = f"Stability AI connection error ({e})."
    elif ("stability" in prov or "sdxl" in prov) and (not api_key or not api_key.strip()):
        fallback_warning = "Stability AI key not provided."

    # 3. Fal.ai, with the model chosen in the owner portal (or the saved key's endpoint).
    elif "fal" in prov and api_key and api_key.strip():
        try:
            fal_model = (model or "fal-ai/flux/schnell").strip().strip("/")
            target_url = (base_url or f"https://fal.run/{fal_model}").rstrip("/")
            headers = {
                "Authorization": f"Key {api_key.strip()}",
                "Content-Type": "application/json"
            }
            body = {"prompt": full_prompt[:3900], "image_size": {"width": w, "height": h}}
            if quality == "high" and "schnell" not in fal_model:
                body["num_inference_steps"] = 40
            async with httpx.AsyncClient(timeout=120.0) as client:
                res = await client.post(target_url, headers=headers, json=body)
                if res.status_code == 200:
                    imgs = res.json().get("images", [])
                    if imgs and "url" in imgs[0]:
                        return {
                            "status": "ok",
                            "imageUrl": imgs[0]["url"],
                            "imagePrompt": clean_prompt,
                            "provider": "fal",
                            "model": fal_model,
                            "style": style,
                            "aspect_ratio": aspect_ratio,
                            "width": w,
                            "height": h
                        }
                fallback_warning = f"Fal.ai returned {res.status_code}."
        except Exception as e:
            logger.warning(f"Fal.ai image generation exception: {e}")
            fallback_warning = f"Fal.ai connection error ({e})."
    elif "fal" in prov and (not api_key or not api_key.strip()):
        fallback_warning = "Fal.ai key not provided."

    # 4. Custom endpoint (Automatic1111 / Comfy / OpenAI-compatible gpt-image)
    elif "custom" in prov and (base_url or "").strip():
        try:
            headers = {"Content-Type": "application/json"}
            if api_key and api_key.strip():
                headers["Authorization"] = f"Bearer {api_key.strip()}"
            raw_url = base_url.strip().rstrip("/")
            looks_openai = any(x in raw_url.lower() for x in ("openai", "/v1/image", "images/generations"))
            is_gpt = (model or "gpt-image").startswith("gpt-image")
            tall_size, wide_size = ("1024x1536", "1536x1024") if is_gpt else ("1024x1792", "1792x1024")
            custom_size = exact_size(model, aspect_ratio) or (wide_size if aspect_ratio == "16:9" else tall_size if aspect_ratio in ("4:5", "9:16") else "1024x1024")
            urls = [raw_url]
            if looks_openai or (model or "").startswith("gpt-image") or (model or "").startswith("dall-e"):
                if raw_url.endswith("/v1"):
                    urls.append(raw_url + "/images/generations")
                elif raw_url.endswith("/v1/image"):
                    urls.append(raw_url + "s/generations")
                elif "/images/generations" not in raw_url:
                    urls.append(raw_url.rstrip("/") + "/images/generations")
            # de-dupe while preserving order
            seen = set()
            urls = [u for u in urls if u and not (u in seen or seen.add(u))]
            openai_body = {
                "model": model or "gpt-image-2.5-flare",
                "prompt": full_prompt[:GPT_PROMPT_MAX if is_gpt else 3900],
                "n": 1,
                "size": custom_size,
            }
            if quality == "high" and is_gpt:
                openai_body["quality"] = "high"
            generic_body = {
                "prompt": full_prompt,
                "model": model or "custom",
                "width": w,
                "height": h,
                "aspect_ratio": aspect_ratio,
            }
            last_err = ""
            bodies = (openai_body,) if (looks_openai or (model or "").startswith("gpt-image") or (model or "").startswith("dall-e") or not model) else (generic_body, openai_body)
            async with httpx.AsyncClient(timeout=170.0) as client:
                for url in urls:
                    for body in bodies:
                        res = await client.post(url, headers=headers, json=body)
                        if res.status_code in (200, 201):
                            try:
                                d = res.json()
                            except Exception:
                                d = {}
                            row = {}
                            if isinstance(d, dict):
                                data = d.get("data")
                                if isinstance(data, list) and data:
                                    row = data[0] if isinstance(data[0], dict) else {}
                            custom_url = (
                                (row.get("url") if row else None)
                                or (d.get("imageUrl") if isinstance(d, dict) else None)
                                or (d.get("url") if isinstance(d, dict) else None)
                                or (d.get("images", [{}])[0].get("url") if isinstance(d, dict) and isinstance(d.get("images"), list) and d.get("images") and isinstance(d.get("images")[0], dict) else None)
                            )
                            b64 = (row.get("b64_json") if row else None) or (d.get("b64_json") if isinstance(d, dict) else None) or (d.get("b64") if isinstance(d, dict) else None)
                            if b64 and not custom_url:
                                custom_url = f"data:image/png;base64,{b64}"
                            if custom_url:
                                return {
                                    "status": "ok",
                                    "imageUrl": custom_url,
                                    "imagePrompt": clean_prompt,
                                    "provider": "custom",
                                    "model": model or "custom",
                                    "style": style,
                                    "aspect_ratio": aspect_ratio,
                                    "width": w,
                                    "height": h,
                                }
                        last_err = f"{res.status_code}: {res.text[:240]}"
                        if res.status_code in (401, 403):
                            break
            fallback_warning = f"Custom image endpoint failed ({last_err})"
        except Exception as e:
            logger.warning(f"Custom image endpoint exception: {e}")
            fallback_warning = f"Custom endpoint error ({e})"
    elif "custom" in prov and not (base_url or "").strip():
        fallback_warning = "Custom image engine needs a Custom Endpoint URL in AI Configuration."
    else:
        fallback_warning = fallback_warning

    if paid or prov != "pollinations":
        return {
            "status": "error",
            "imageUrl": None,
            "imagePrompt": clean_prompt,
            "provider": prov,
            "model": model,
            "warning": fallback_warning or f"{prov or 'The image'} engine did not return an image.",
            "fallback": False,
        }

    # Pollinations, only when staff chose it as the image engine.
    fallback_url = generate_image_url(full_prompt, style="", width=w, height=h, aspect_ratio=aspect_ratio)
    image_url = ""
    try:
        from app.services.social_publisher import fetch_image_bytes
        from app.services.media_store import store_image_bytes
        raw, mime = await fetch_image_bytes(fallback_url)
        if raw:
            rel = store_image_bytes(raw, mime)
            image_url = rel or fallback_url
    except Exception as img_err:
        logger.warning(f"Could not cache generated image locally: {img_err}")
    if not image_url:
        return {
            "status": "error",
            "imageUrl": None,
            "imagePrompt": clean_prompt,
            "provider": "pollinations",
            "model": "flux",
            "warning": "Pollinations did not return an image.",
            "fallback": False,
        }
    resp = {
        "status": "ok",
        "imageUrl": image_url,
        "imagePrompt": clean_prompt,
        "provider": "pollinations",
        "model": "flux",
        "style": style,
        "aspect_ratio": aspect_ratio,
        "width": w,
        "height": h,
        "fallback": False,
        "warning": None,
    }
    return resp


async def generate_complete_social_package(
    topic: str,
    company_name: str = "",
    company_pitch: str = "",
    company_context: str = "",
    linkedin_directive: str = "",
    existing_copy: str = "",
    existing_headline: str = "",
    api_key: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    image_api_key: Optional[str] = None,
    image_provider: Optional[str] = None,
    image_model: Optional[str] = None,
    image_base_url: Optional[str] = None,
    style: str = DEFAULT_STYLE,
    aspect_ratio: str = "4:5",
    adapt_per_channel: bool = False,
    skip_image: bool = False,
    revision_note: str = "",
    channel: str = "linkedin",
    db: Any = None
) -> Dict[str, Any]:
    """
    Generates a full social media package:
    - Scroll hook
    - LinkedIn structured copy
    - X (Twitter) punchy copy (<280 chars)
    - Smart hashtags
    - Call to action (CTA)
    - First comment text
    - Image prompt & URL
    - Alt text
    """
    from app.services.llm_gateway import call_open_chat_llm, output_token_limit

    user_plan = (topic or "").strip()
    brand = (company_name or "").strip()
    kb_bits = []
    if brand:
        kb_bits.append(f"Company: {brand}")
    if (company_pitch or "").strip():
        kb_bits.append(f"Offering: {company_pitch.strip()}")
    if (company_context or "").strip():
        kb_bits.append(company_context.strip())
    kb_block = "\n".join(kb_bits)
    clean_topic = user_plan or (company_pitch or "").strip() or "Write about this company's actual offering from the profile. Do not invent another business."
    li_rules = (linkedin_directive or "").strip() or linkedin_craft_brief(brand, company_pitch, company_context)
    draft = (existing_copy or "").strip()
    headline = (existing_headline or "").strip()
    note = (revision_note or "").strip()
    want_n = requested_hashtag_count(note)
    draft_block = ""
    if headline:
        draft_block += f"\nExisting headline (this is the visible post title — revise it when the request mentions headline/title, or when a rewrite would make it stale):\n{headline}\n"
    if draft:
        draft_block += f"\nExisting draft (KEEP names, files, meetings, numbers unless the revision asks to change them):\n{draft}\n"
    if note:
        draft_block += (
            "\nREVISION REQUEST (apply this to headline, hook, body, hashtags, CTA — not a new topic). "
            "If the request is only about the headline, keep hook/body/hashtags unless they asked to change those too:\n"
            f"{note}\n"
        )

    plan_hint = clean_topic.replace('"', "'")[:280]
    if adapt_per_channel:
        copy_schema = f'''
  "copy": "Canonical LinkedIn body 120-220 words about the user's plan ({plan_hint}). Educational first. {company_name} once, naturally.",
  "linkedin_copy": "Same LinkedIn post body without hashtags.",
  "facebook_copy": "Facebook version, conversational.",
  "instagram_copy": "Instagram caption, line breaks, hashtags at end.",
  "threads_copy": "Short take under 400 chars.",
  "x_copy": "Tweet under 240 chars, same claim."'''
    else:
        copy_schema = f'''
  "copy": "LinkedIn body 120-220 words about the user's plan ({plan_hint}). Short mobile paragraphs. No hashtags in this field. {company_name} once if it earns a sentence. No fake stats."'''
    ch = norm_channel(channel)
    channel_rule = ""
    if not adapt_per_channel and ch in CHANNEL_RULES:
        channel_rule = f"\nTHIS POST IS FOR {ch.upper()}. {CHANNEL_RULES[ch]} \"copy\" holds the core message in 1-3 sentences.\n"
        copy_schema += ',\n  "channel_text": "The finished post for this channel, exactly as it should be published."'

    # 1. Attempt LLM generation if credentials available
    system_prompt = f"""{li_rules}

You ghostwrite for this company using ONLY the profile facts. Sound like a practitioner a peer would stop scrolling to read.

USER POST PLAN (this is the thought to write — do not replace it with a stock angle):
{clean_topic[:4000]}
{draft_block}
Company profile (use only these facts; do not invent metrics, customers, systems, URLs, or offerings):
{kb_block or "No extra facts supplied."}

If the plan is detailed, execute that plan. If the plan is a short thought, expand it using the profile. Never switch industry.
{channel_rule}{f"HASHTAG OVERRIDE: the user asked for {want_n} hashtags. Put exactly {want_n} items in the hashtags array. Do not clamp to 3–6." if want_n else "Default: 3–6 hashtags unless the revision asks for a different count."}

Banned: delve, game-changer, revolutionary, synergy, leverage, unlock, in today's fast-paced world, slogan closers, fake statistics.

Return ONLY valid JSON:
{{
  "postTitle": "Visible post headline, max 8 words. Revise it when the user asks to change the headline/title, and whenever a rewrite makes the old headline stale.",
  "hook": "1-2 line curiosity hook",
{copy_schema}
  "hashtags": ["#Tag1", "#Tag2", "#Tag3"],
  "cta": "The closing question already in the post",
  "first_comment": "Useful follow-up, not a sales pitch",
  "imageConcept": "One concise paragraph describing a concrete scene about this post's exact topic, as the user described it, for this company: subject, setting, light, mood",
  "imageHeadline": "Short label for the picture (it is NOT drawn on it)",
  "image_prompt": "A detailed prompt for an image model: the scene, camera angle and lens or illustration style, lighting and colours that suit {company_name}. Never ask for any text, letters, numbers, logos, charts or screens in the image.",
  "alt_text": "Plain-language image description",
  "recommended_time": "Tue 09:30"
}}"""
    if note:
        tag_rule = (
            f"Use exactly {want_n} hashtags in the hashtags array. Ignore the usual 3–6 cap for this revision."
            if want_n
            else "Keep 3–6 hashtags unless the revision asks for a different count."
        )
        user_msg = (
            "Revise the existing draft using the revision request. Return the FULL post JSON "
            "(postTitle, hook, copy, hashtags, cta). Apply the note to headline, hook, body, and hashtags. "
            f"{tag_rule} "
            "Stay on the same topic and company facts. Do not invent a new angle. "
            "Do not change the image concept unless the request is about the image."
        )
    elif draft:
        user_msg = ("Rewrite the draft. Keep names and numbers. Stay on the user's plan. "
                    + (f"Follow the {ch} channel rule." if channel_rule else "Keep 120-220 words, 3-6 hashtags."))
    elif channel_rule:
        user_msg = f"Write one complete {ch} post + matching image brief, following the {ch} channel rule. About the user's post plan, grounded in the company profile."
    else:
        user_msg = (
            "Write one complete LinkedIn post + matching image brief.\n"
            "About the user's post plan. Grounded in the company profile. 120-220 words, 3-6 hashtags."
        )

    llm_payload = None
    generation_source = "fallback"

    async def _ask(extra: str = "") -> Optional[Dict[str, Any]]:
        res = await call_open_chat_llm(
            messages=[{"role": "user", "content": user_msg + extra}],
            system_prompt=system_prompt,
            api_key=api_key,
            provider=provider,
            model=model,
            base_url=base_url,
            temperature=0.7,
            max_tokens=output_token_limit(provider, 4000),  # room for the whole post, the picture brief and the extras
            scope="scheduler",
            db=db,
        )
        if not (res and res.get("success") and res.get("reply")):
            return None
        reply_str = res["reply"].strip()
        # Extract JSON if enclosed in code fences
        if "```" in reply_str:
            m = re.search(r"```(?:json)?\s*({[\s\S]*?})\s*```", reply_str)
            if m:
                reply_str = m.group(1)
        payload = json.loads(reply_str)
        payload["_cut_off"] = bool(res.get("truncated"))
        return payload

    try:
        llm_payload = await _ask()
        # A post that stops mid-sentence is never shown: ask once more, and if it still stops, end it at its last full sentence.
        if llm_payload and (llm_payload.get("_cut_off") or looks_cut_off(llm_payload.get("copy") or llm_payload.get("channel_text") or "")):
            again = await _ask("\n\nYour last reply stopped in the middle of a sentence. Write the complete post and finish every sentence, including the closing question.")
            if again and not (again.get("_cut_off") or looks_cut_off(again.get("copy") or again.get("channel_text") or "")):
                llm_payload = again
            else:
                for k in ("copy", "channel_text"):
                    if llm_payload.get(k) and looks_cut_off(llm_payload[k]):
                        llm_payload[k] = trim_to_sentence(llm_payload[k])
        if llm_payload:
            llm_payload.pop("_cut_off", None)
            generation_source = "llm"
    except Exception as e:
        logger.warning(f"LLM package generation fallback triggered: {e}")
        llm_payload = None

    # 2. Fallback: craft brief + company profile facts only.
    if not llm_payload:
        llm_payload = _fallback_linkedin_package(clean_topic, brand, company_pitch)
        if draft and len(draft) >= 80:
            llm_payload["copy"] = strip_ai_slop(draft)
            llm_payload["hook"] = draft.split("\n")[0][:180]

    finalize_text_package(
        llm_payload, clean_topic=clean_topic, brand=brand, headline=headline,
        want_n=want_n, adapt_per_channel=adapt_per_channel, generation_source=generation_source,
    )
    if channel_rule:
        apply_channel(llm_payload, ch)
    if skip_image:
        llm_payload["imageUrl"] = None
        llm_payload["skipImage"] = True
        return llm_payload
    await render_package_image(
        llm_payload, clean_topic=clean_topic, brand=brand,
        image_provider=image_provider, image_api_key=image_api_key, image_model=image_model,
        image_base_url=image_base_url, style=style, aspect_ratio=aspect_ratio, db=db,
    )
    return llm_payload


def finalize_text_package(
    llm_payload: Dict[str, Any],
    *,
    clean_topic: str,
    brand: str,
    headline: str = "",
    want_n: Optional[int] = None,
    adapt_per_channel: bool = False,
    generation_source: str = "llm",
) -> Dict[str, Any]:
    """Clean and assemble a writer reply into the post package the scheduler stores."""
    max_n = want_n or 6
    no_pad = want_n is not None
    for k in ("copy", "linkedin_copy", "facebook_copy", "instagram_copy", "threads_copy", "x_copy", "channel_text", "hook", "cta", "postTitle", "imageHeadline", "imageConcept"):
        if llm_payload.get(k):
            llm_payload[k] = strip_ai_slop(str(llm_payload.get(k)))

    llm_payload["_company"] = brand
    llm_payload["_max_hashtags"] = max_n
    llm_payload["_no_pad_hashtags"] = no_pad
    merged_tags = list(llm_payload.get("hashtags") or [])
    if want_n:
        merged_tags.extend(re.findall(r"#[A-Za-z0-9_]+", str(llm_payload.get("copy") or "")))
    llm_payload["hashtags"] = normalize_hashtags(
        merged_tags,
        company=brand,
        max_n=max_n,
        pad=not no_pad,
    )
    llm_payload["postTitle"] = (llm_payload.get("postTitle") or headline or clean_topic)[:80]
    llm_payload["imageHeadline"] = (llm_payload.get("imageHeadline") or llm_payload.get("image_headline") or "")[:80]
    llm_payload["imageConcept"] = llm_payload.get("imageConcept") or llm_payload.get("image_concept") or clean_topic
    llm_payload["image_concept"] = llm_payload["imageConcept"]
    llm_payload["image_headline"] = llm_payload["imageHeadline"]

    canonical_body = (llm_payload.get("copy") or llm_payload.get("linkedin_copy") or "").strip()
    llm_payload["copy"] = canonical_body
    assembled = assemble_linkedin_post(llm_payload)
    if not adapt_per_channel:
        llm_payload["linkedin_copy"] = assembled
        llm_payload["facebook_copy"] = assembled
        llm_payload["instagram_copy"] = assembled
        llm_payload["threads_copy"] = fit_text(assembled, 400)
        llm_payload["x_copy"] = fit_text(llm_payload.get("x_copy") or llm_payload.get("hook") or assembled, 270)
        llm_payload["copy"] = assembled
    else:
        llm_payload["linkedin_copy"] = assemble_linkedin_post({**llm_payload, "copy": llm_payload.get("linkedin_copy") or canonical_body})
        llm_payload["copy"] = assembled
    llm_payload["adaptPerChannel"] = bool(adapt_per_channel)
    llm_payload["imagePrompt"] = llm_payload.get("image_prompt") or llm_payload.get("imagePrompt") or ""
    llm_payload["image_prompt"] = llm_payload["imagePrompt"]
    llm_payload["generationSource"] = generation_source
    llm_payload["needsHumanReview"] = generation_source != "llm"
    llm_payload["topic"] = clean_topic
    return llm_payload


async def render_package_image(
    llm_payload: Dict[str, Any],
    *,
    clean_topic: str,
    brand: str,
    image_provider: Optional[str] = None,
    image_api_key: Optional[str] = None,
    image_model: Optional[str] = None,
    image_base_url: Optional[str] = None,
    style: str = DEFAULT_STYLE,
    aspect_ratio: str = "4:5",
    db: Any = None,
    quality: str = "standard",
) -> Dict[str, Any]:
    """Render the post image. The text-model key is never reused for images: the image
    engine resolves its own key (see resolve_image_credentials)."""
    img_prompt = linkedin_image_prompt(llm_payload, clean_topic, brand)
    width, height = ASPECT_RATIOS.get(aspect_ratio, (1080, 1350))
    img_res = await generate_image_with_provider(
        prompt=img_prompt,
        provider=image_provider,
        api_key=image_api_key,
        model=image_model,
        base_url=image_base_url,
        style=style,
        aspect_ratio=aspect_ratio,
        width=width,
        height=height,
        db=db,
        quality=quality,
    )
    llm_payload["imageUrl"] = img_res.get("imageUrl")
    llm_payload["imagePrompt"] = img_prompt
    llm_payload["image_prompt"] = img_prompt
    if img_res.get("imageUrl"):
        llm_payload["alt_text"] = alt_from_prompt(img_prompt)
    llm_payload["imageProvider"] = img_res.get("provider")
    llm_payload["imageModel"] = img_res.get("model")
    llm_payload["style"] = style
    llm_payload["aspect_ratio"] = aspect_ratio
    llm_payload["width"] = img_res.get("width", width)
    llm_payload["height"] = img_res.get("height", height)
    if img_res.get("warning"):
        llm_payload["imageWarning"] = img_res["warning"]
    return llm_payload


class BatchWriteError(Exception):
    """The batched writer reply was cut off or unreadable; retry with fewer posts."""


_ARRAY_RE = re.compile(r"\[[\s\S]*\]")


async def write_post_batch(
    items: List[Dict[str, Any]],
    company_name: str = "",
    company_pitch: str = "",
    company_context: str = "",
    linkedin_directive: str = "",
    api_key: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    db: Any = None,
) -> Dict[str, Dict[str, Any]]:
    """Write up to 5 new posts in ONE model call. items: [{key, plan, headline, channel, date}].

    Returns {key: finalized package without image}. Raises BatchWriteError when the reply is
    cut off or does not contain every post, so the caller can retry with smaller batches.
    """
    from app.services.llm_gateway import call_open_chat_llm, output_token_limit

    brand = (company_name or "").strip()
    kb_bits = [f"Company: {brand}" if brand else "", f"Offering: {company_pitch.strip()}" if (company_pitch or "").strip() else "", (company_context or "").strip()]
    kb_block = "\n".join(b for b in kb_bits if b)
    li_rules = (linkedin_directive or "").strip() or linkedin_craft_brief(brand, company_pitch, company_context)

    channel_rules = channel_rules_for([it.get("channel") or "linkedin" for it in items])
    lines = []
    for it in items:
        plan = (it.get("plan") or it.get("headline") or company_pitch or "Write about this company's actual offering.").strip()
        lines.append(
            f'- key: {it["key"]} | channel: {it.get("channel") or "linkedin"} | date: {it.get("date") or ""}\n'
            f'  headline idea: {(it.get("headline") or "").strip()[:140]}\n'
            f'  post plan: {plan[:1200]}'
        )

    system_prompt = f"""{li_rules}

You ghostwrite for this company using ONLY the profile facts. Sound like a practitioner a peer would stop scrolling to read.

Company profile (use only these facts; do not invent metrics, customers, systems, URLs, or offerings):
{kb_block or "No extra facts supplied."}

Write one complete, distinct post for EACH item below, for that item's channel. Each post follows its own plan; do not reuse hooks or openings across posts. If a plan is a short thought, expand it using the profile. Never switch industry.
{channel_rules}
Banned: delve, game-changer, revolutionary, synergy, leverage, unlock, in today's fast-paced world, slogan closers, fake statistics.

Return ONLY a valid JSON array with exactly one object per item, in the same order:
[{{"key": "item key", "postTitle": "Visible headline, max 8 words", "hook": "1-2 line hook", "copy": "LinkedIn: body 120-220 words, short mobile paragraphs, no hashtags. Other channels: the core message in 1-3 sentences", "channel_text": "Other channels only: the finished post exactly as it should be published, following that channel's rule. Empty for LinkedIn", "hashtags": ["#Tag1", "#Tag2", "#Tag3"], "cta": "Closing question in the post", "first_comment": "Useful follow-up", "imageConcept": "One paragraph describing a concrete scene about this item's exact topic, for this company: subject, setting, light, mood", "imageHeadline": "Short label for the picture (not drawn on it)", "image_prompt": "Detailed image-model prompt: scene, camera or illustration style, light, colours. No text, letters, logos, charts or screens in the image", "alt_text": "Plain image description"}}]"""

    res = await call_open_chat_llm(
        messages=[{"role": "user", "content": "Items:\n" + "\n".join(lines)}],
        system_prompt=system_prompt,
        api_key=api_key,
        provider=provider,
        model=model,
        base_url=base_url,
        temperature=0.7,
        max_tokens=output_token_limit(provider, 1400 * len(items) + 400),
        db=db,
        scope="scheduler",
    )
    if not res or not res.get("success"):
        raise RuntimeError((res or {}).get("error") or "The writing AI did not answer.")
    if res.get("truncated"):
        raise BatchWriteError("reply cut off")
    reply = (res.get("reply") or "").strip()
    m = _ARRAY_RE.search(reply)
    try:
        rows = json.loads(m.group(0) if m else reply)
    except Exception as err:
        raise BatchWriteError(f"unreadable reply: {err}")
    if not isinstance(rows, list):
        raise BatchWriteError("reply is not a list")

    by_key = {str(r.get("key")): r for r in rows if isinstance(r, dict) and r.get("key") is not None}
    if len(items) == 1 and not by_key and rows and isinstance(rows[0], dict):
        by_key = {str(items[0]["key"]): rows[0]}
    missing = [it["key"] for it in items if str(it["key"]) not in by_key]
    if missing:
        raise BatchWriteError(f"missing posts {missing}")

    out: Dict[str, Dict[str, Any]] = {}
    for it in items:
        payload = dict(by_key[str(it["key"])])
        plan = (it.get("plan") or it.get("headline") or "").strip()
        out[str(it["key"])] = apply_channel(finalize_text_package(
            payload, clean_topic=plan or brand, brand=brand, headline=(it.get("headline") or ""),
        ), it.get("channel") or "linkedin")
    return out
