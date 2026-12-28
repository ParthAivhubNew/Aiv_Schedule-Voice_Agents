"""The public policy pages app reviewers open: right company, every network, and served by the app itself."""
import asyncio

import httpx

from app.api import policy_pages as PP

NETWORKS = ("Facebook", "Instagram", "Threads", "LinkedIn", "X", "Reddit", "Telegram", "WhatsApp")


def _get(path):
    from app.main import app

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            return await c.get(path)

    return asyncio.run(go())


def test_every_page_names_the_company_and_every_network(monkeypatch):
    monkeypatch.setattr(PP, "_company_details", lambda: asyncio.sleep(0, ""))
    for path in ("/privacy", "/privacy-policy", "/terms", "/terms-of-service", "/data-deletion"):
        res = _get(path)
        assert res.status_code == 200 and "AIVHUB LTD" in res.text and "support@aivhub.com" in res.text, path
        assert not [n for n in NETWORKS if n not in res.text], path


def test_pages_still_open_when_the_saved_details_cannot_be_read(monkeypatch):
    async def broken(_db):
        raise RuntimeError("down")

    monkeypatch.setattr(PP, "load_notice", broken)
    assert "<h1>Privacy Policy</h1>" in _get("/privacy").text


def test_saved_address_and_ico_number_show_escaped(monkeypatch):
    notice = {"address": "1 High St <b>", "ico_number": "ZA1"}
    monkeypatch.setattr(PP, "load_notice", lambda _db: asyncio.sleep(0, notice))
    page = _get("/privacy").text
    assert "1 High St &lt;b&gt;" in page and "number ZA1." in page


def test_the_privacy_page_covers_the_extension(monkeypatch):
    monkeypatch.setattr(PP, "_company_details", lambda: asyncio.sleep(0, ""))
    page = _get("/privacy").text
    for said in ('id="extension"', "Gmail", "Google Calendar", "shared between our customers", "Limited Use requirements"):
        assert said in page, said
