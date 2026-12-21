"""A company's logo, taken from its own website and kept on our server.

The browser asks us (never the company's site), so searching never tells a company, or anyone else, who looked at it. We read the
site's own icon (apple-touch-icon, then the page's icon links, then /favicon.ico), keep it for a month, and remember a miss for a
week. Only public internet addresses are read (see safe_fetch), with a small download and a short timeout."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

from app.services.safe_fetch import FetchRefused, _check

logger = logging.getLogger("logos")

LOGO_DIR = Path(__file__).resolve().parents[2] / "data" / "logos"
HIT_TTL = 30 * 86400
MISS_TTL = 7 * 86400
MAX_PAGE = 300_000
MAX_IMAGE = 400_000
_LIMIT = asyncio.Semaphore(6)
_LINK = re.compile(r"<link\b[^>]*>", re.I)
_ATTR = re.compile(r"""([a-zA-Z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_MAGIC = ((b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"), (b"\x00\x00\x01\x00", "image/x-icon"))


def _kind(data: bytes) -> str:
    for magic, kind in _MAGIC:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _has_picture(data: bytes) -> bool:
    """False for an icon that shows nothing: fully transparent, or only white. Some sites ship a blank 16x16 favicon, which would
    show as an empty box. An image Pillow cannot read is kept, because the browser may still draw it."""
    try:
        import io

        from PIL import Image

        im = Image.open(io.BytesIO(data)).convert("RGBA")
        im.thumbnail((48, 48))
        px = list(im.getdata())
        return sum(1 for r, g, b, a in px if a > 40 and min(r, g, b) < 245) >= max(4, len(px) // 100)
    except Exception:
        return True


async def _read(client: httpx.AsyncClient, url: str, cap: int, whole: bool = False) -> Optional[Tuple[bytes, str]]:
    """The body (up to cap bytes) and final address of a public page, following a few redirects. With whole=True an image bigger than cap
    is refused, not cut short: a cut-off image would show broken."""
    current = url
    for _ in range(4):
        await _check(current)
        async with client.stream("GET", current) as r:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                current = urljoin(current, r.headers["location"])
                continue
            if r.status_code >= 400:
                return None
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > cap:
                    if whole:
                        return None
                    break
            return body[:cap], current
    return None


_JSONLD = re.compile(r"""<script[^>]+application/ld\+json[^>]*>(.*?)</script>""", re.I | re.S)
_IMG = re.compile(r"<img\b[^>]*>", re.I)
_SVG = re.compile(r"\.svg(\?|$)", re.I)


def _declared_logo(html: str, base: str) -> List[str]:
    """The logo a site declares for search engines (schema.org Organization 'logo'). It is meant to be the logo, so it is the best source."""
    import json

    out: List[str] = []

    def walk(node) -> None:
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            logo = node.get("logo")
            if isinstance(logo, dict):
                logo = logo.get("url") or logo.get("contentUrl")
            if isinstance(logo, str) and logo.strip() and not _SVG.search(logo):
                out.append(urljoin(base, logo.strip()))
            for v in node.values():
                if isinstance(v, (list, dict)):
                    walk(v)

    for block in _JSONLD.findall(html or ""):
        try:
            walk(json.loads(block))
        except ValueError:
            continue
    return list(dict.fromkeys(out))


def _logo_images(html: str, base: str) -> List[str]:
    """Images on the homepage that call themselves the logo (in the file name, class, id or alt text). Pictures that are not
    labelled as a logo are never taken, so a banner or a photo is not mistaken for one."""
    out = []
    for tag in _IMG.findall((html or "")[:120_000]):
        attrs = {m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3)) for m in _ATTR.finditer(tag)}
        src = attrs.get("src") or attrs.get("data-src") or ""
        label = " ".join([src, attrs.get("class") or "", attrs.get("id") or "", attrs.get("alt") or ""]).lower()
        if src and not src.startswith("data:") and not _SVG.search(src) and "logo" in label and "sprite" not in label:
            out.append(urljoin(base, src))
    return list(dict.fromkeys(out))


def _icon_links(html: str, base: str) -> List[str]:
    found = []
    for tag in _LINK.findall(html or ""):
        attrs = {m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3)) for m in _ATTR.finditer(tag)}
        rel = (attrs.get("rel") or "").lower()
        href = attrs.get("href") or ""
        if not href or "icon" not in rel or "mask-icon" in rel:
            continue
        size = max([int(n) for n in re.findall(r"\d+", attrs.get("sizes") or "")] or [0])
        score = (3 if "apple-touch-icon" in rel else 2 if size >= 64 else 1, size)
        found.append((score, urljoin(base, href)))
    return [u for _, u in sorted(found, reverse=True)]


SIZE = 64


def _shrink(data: bytes, kind: str) -> Tuple[bytes, str]:
    """The logo as a small square WebP (64 px, transparent padding, never stretched). A few KB each, so every company in the register can
    have one. An image Pillow cannot convert is kept as it came."""
    try:
        import io

        from PIL import Image

        im = Image.open(io.BytesIO(data)).convert("RGBA")
        im.thumbnail((SIZE, SIZE))
        tile = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        tile.paste(im, ((SIZE - im.width) // 2, (SIZE - im.height) // 2))
        out = io.BytesIO()
        tile.save(out, "WEBP", quality=85, method=6)
        return out.getvalue(), "image/webp"
    except Exception:
        return data, kind


def host_of(site: str) -> str:
    """The key a company website is kept under: its host without "www.", lower case. "" when it is not a real address."""
    try:
        parsed = urlparse(site if "://" in str(site) else "https://" + str(site))
        host = (parsed.hostname or "").lower()
    except ValueError:  # a stray bracket ("http://[abc") is "Invalid IPv6 URL": not an address, and never worth stopping for
        return ""
    host = host[4:] if host.startswith("www.") else host
    return host if "." in host else ""


def _paths(host: str) -> Tuple[Path, Path, Path]:
    key = hashlib.sha1(("v3:" + host).encode()).hexdigest()  # v3: logos kept before they were shrunk to 64 px WebP (v2: before blank icons were skipped) are not reused
    return LOGO_DIR / f"{key}.bin", LOGO_DIR / f"{key}.type", LOGO_DIR / f"{key}.none"


BLOCKED = "blocked"


def _covering(host: str) -> List[str]:
    """The host and every parent a block on it could be kept under: shop.acme.co.uk -> shop.acme.co.uk, acme.co.uk, co.uk."""
    parts = host.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


async def blocked_hosts(db, hosts: List[str]) -> set:
    """The hosts whose logo must not be shown: the host itself, or a parent of it, was taken down at the company's request."""
    from sqlalchemy import select

    from app.models.models import LogoHost

    want = {h: _covering(h) for h in hosts if h}
    keys = {k for ks in want.values() for k in ks}
    if not keys:
        return set()
    hit = set((await db.execute(select(LogoHost.host).where(LogoHost.host.in_(keys), LogoHost.status == BLOCKED))).scalars().all())
    return {h for h, ks in want.items() if hit.intersection(ks)}


async def is_blocked(db, site: str) -> bool:
    host = host_of(site)
    return bool(host) and bool(await blocked_hosts(db, [host]))


def forget(host: str) -> None:
    """Delete the logo kept on disk for this host, so nothing of a taken-down logo stays on our server."""
    for path in _paths(host):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _fresh(path: Path, ttl: int) -> bool:
    try:
        return time.time() - path.stat().st_mtime < ttl
    except OSError:
        return False


async def logo_for(site: str) -> Optional[Tuple[bytes, str]]:
    """(image bytes, content type) for a company website, or None when it has no usable icon."""
    host = host_of(site)
    if not host:
        return None
    data_f, type_f, none_f = _paths(host)
    if _fresh(data_f, HIT_TTL):
        try:
            return data_f.read_bytes(), type_f.read_text().strip() or "image/png"
        except OSError:
            pass
    if _fresh(none_f, MISS_TTL):
        return None
    result: Optional[Tuple[bytes, str]] = None
    async with _LIMIT:
        try:
            from app.services.crawler_service import USER_AGENT

            async with httpx.AsyncClient(timeout=4.0, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
                candidates: List[str] = []
                roots = [host, "www." + host]  # some sites only answer on one of the two
                served = host
                for root in roots:
                    try:
                        page = await _read(client, f"https://{root}/", MAX_PAGE)
                    except (FetchRefused, httpx.HTTPError):
                        continue
                    if page:
                        served = root
                        html = page[0].decode("utf-8", "ignore")
                        icons = _icon_links(html, page[1])
                        # sharpest first: the declared logo, the big icons (apple-touch-icon), the homepage's own logo image, then the small icons
                        candidates = (_declared_logo(html, page[1])[:2] + icons[:1] + _logo_images(html, page[1])[:2] + icons[1:3])
                        break
                for url in candidates[:6] + [f"https://{served}/apple-touch-icon.png", f"https://{served}/favicon.ico"]:
                    try:
                        got = await _read(client, url, MAX_IMAGE, whole=True)
                    except (FetchRefused, httpx.HTTPError):
                        continue
                    if got and len(got[0]) >= 200 and _kind(got[0]) and _has_picture(got[0]):
                        result = _shrink(got[0], _kind(got[0]))
                        break
        except Exception as err:  # a logo is a nicety: never an error
            logger.debug(f"[logos] {host}: {err}")
    try:
        LOGO_DIR.mkdir(parents=True, exist_ok=True)
        if result:
            data_f.write_bytes(result[0])
            type_f.write_text(result[1])
        else:
            none_f.write_text("")
    except OSError:
        pass
    return result
