"""The starter kit a partner downloads from the Partner programme screen.

A zip whose folders match the partner's own project: they unzip it into the project folder and run one check. Each kit is
made for that partner (their publishable key, Outreach's address, their first web address filled in). The secret key is never
in it: it is shown once in the dashboard and the partner pastes it into a .env file.

Templates live in templates/common (every kit) and templates/<stack> (one kit). A {{NAME}} in a template is filled in here.
"""
from __future__ import annotations

import html
import io
import re
import zipfile
from pathlib import Path
from typing import Dict, Iterator, Tuple

_DIR = Path(__file__).resolve().parent / "templates"

STACKS: Dict[str, str] = {
    "vite": "A Vite or React app (no server of its own)",
    "node": "Your own Node / Express server",
    "next": "Next.js",
    "python": "Python (Flask)",
    "php": "PHP",
}

# The address on the partner's own server that hands out a pass. PHP answers on a file name; the rest on a path.
PASS = {"php": "/outreach-start.php"}

# Where the test page goes: the folder the partner's site serves files from.
_TEST_PAGE = {"vite": "public/outreach-test.html", "node": "public/outreach-test.html", "next": "public/outreach-test.html",
              "python": "outreach-test.html", "php": "outreach-test.html"}


def _files(stack: str) -> Iterator[Tuple[str, str]]:
    """(path inside the zip, template text) for the common files and the chosen stack's."""
    for folder in ("common", stack):
        base = _DIR / folder
        for path in sorted(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"):
            name = path.relative_to(base).as_posix()
            yield (_TEST_PAGE[stack] if name == "outreach-test.html" else name), path.read_text(encoding="utf-8")


def snippet(name: str, *, client_id: str = "pk_YOUR_PUBLISHABLE_KEY", host: str = "https://YOUR-OUTREACH-HOST", pass_url: str = "/outreach-start") -> str:
    """One page snippet from the kit with the given values filled in. The Docs page shows these same files, so the two never differ."""
    text = (_DIR / "common" / "snippets" / name).read_text(encoding="utf-8")
    for key, value in {"CLIENT_ID": client_id, "HOST": host.rstrip("/"), "PASS": pass_url}.items():
        text = text.replace("{{" + key + "}}", value)
    return text.strip("\n") + "\n"


def server_file(stack: str, *, host: str = "https://YOUR-OUTREACH-HOST") -> Tuple[str, str]:
    """(file name, text) of the server piece for one stack, as the kit ships it."""
    for path in sorted((_DIR / stack).rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc" and path.name != "START-HERE.txt" and not path.name.endswith(".d.mts"):
            return path.relative_to(_DIR / stack).as_posix(), path.read_text(encoding="utf-8").replace("{{HOST}}", host.rstrip("/"))
    raise ValueError(stack)


def build(stack: str, *, client_id: str, host: str, origin: str, company: str) -> bytes:
    """The zip for one partner and one stack, as bytes."""
    if stack not in STACKS:
        raise ValueError(f"stack must be one of: {', '.join(STACKS)}")
    values = {"CLIENT_ID": client_id, "HOST": host.rstrip("/"), "ORIGIN": (origin or "https://app.yourproduct.com").rstrip("/"),
              "COMPANY": (company or "your company").strip(), "PASS": PASS.get(stack, "/outreach-start"), "STACK": stack}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in _files(stack):
            for key, value in values.items():
                text = text.replace("{{" + key + "}}", html.escape(value) if name.endswith(".html") else value)
            left = re.search(r"\{\{[A-Z_]+\}\}", text)  # JSX has {{ }} of its own: only {{NAME}} counts
            if left:
                raise ValueError(f"{name} still has an unfilled placeholder {left.group(0)}")
            z.writestr(name, text)
    return out.getvalue()


# ── The one-snippet kit: no server file, no secret key ───────────────────────────────────────────────────────
SNIPPET = "snippet"
_EXTENSION = Path(__file__).resolve().parent / "extension"
_EXTENSION_FIREFOX = Path(__file__).resolve().parent / "extension_firefox"
_EXTENSION_LINKEDIN = Path(__file__).resolve().parent / "extension_linkedin"


def build_snippet(*, client_id: str, host: str, company: str) -> bytes:
    """The zip a new partner gets: their snippet (key filled in), a test page, and the Chrome extension already paired to them.
    The publishable key is the only credential in it, and that one is meant to sit in a web page."""
    values = {"CLIENT_ID": client_id, "HOST": host.rstrip("/"), "COMPANY": (company or "your company").strip()}

    def fill(text: str, escape: bool = False) -> str:
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", html.escape(value) if escape else value)
        left = re.search(r"\{\{[A-Z_]+\}\}", text)
        if left:
            raise ValueError(f"an unfilled placeholder {left.group(0)}")
        return text

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted((_DIR / SNIPPET).iterdir()):
            z.writestr(path.name, fill(path.read_text(encoding="utf-8"), escape=path.suffix == ".html"))
        for path in sorted(p for p in _EXTENSION.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            name = "extension/" + path.relative_to(_EXTENSION).as_posix()
            if path.suffix in (".json", ".js", ".html", ".css"):
                z.writestr(name, fill(path.read_text(encoding="utf-8")))
            else:
                z.writestr(name, path.read_bytes())
        # Firefox: the same panel and icons with its own manifest and toolbar handler. Edge uses the Chrome folder as it is.
        for path in sorted(p for p in _EXTENSION.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            rel = path.relative_to(_EXTENSION).as_posix()
            if rel in ("manifest.json", "background.js"):
                continue
            name = "extension-firefox/" + rel
            if path.suffix in (".json", ".js", ".html", ".css"):
                z.writestr(name, fill(path.read_text(encoding="utf-8")))
            else:
                z.writestr(name, path.read_bytes())
        for path in sorted((_EXTENSION_FIREFOX).iterdir()):
            z.writestr("extension-firefox/" + path.name, fill(path.read_text(encoding="utf-8")))
    return out.getvalue()


def own_extension_files(*, host: str, client_id: str = "pk_outreach_own") -> Dict[str, bytes]:
    """Our own Chrome extension (not given to partners): the partner panel plus the LinkedIn reader, with its own manifest and id.
    {path inside the extension folder: bytes}."""
    import json

    values = {"CLIENT_ID": client_id, "HOST": host.rstrip("/")}
    files: Dict[str, bytes] = {}
    for base in (_EXTENSION, _EXTENSION_LINKEDIN):
        for path in sorted(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            data = path.read_bytes()
            if path.suffix in (".json", ".js", ".html", ".css"):
                text = data.decode("utf-8")
                for key, value in values.items():
                    text = text.replace("{{" + key + "}}", value)
                data = text.encode("utf-8")
            files[path.relative_to(base).as_posix()] = data
    cfg = json.loads(files["config.json"])
    cfg["linkedin"] = True
    cfg["tool"] = True  # a tool beside the pages you work on: no app screens inside the panel
    files["config.json"] = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
    return files


def build_own_extension(*, host: str, client_id: str = "pk_outreach_own") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in own_extension_files(client_id=client_id, host=host).items():
            z.writestr("extension/" + name, data)
    return out.getvalue()


def build_store_extension(*, host: str) -> bytes:
    """Our own extension as the Chrome Web Store takes it: manifest.json at the top of the zip, and no "key" (the store gives the id)."""
    import json

    files = own_extension_files(host=host)
    manifest = json.loads(files["manifest.json"])
    manifest.pop("key", None)
    files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()
