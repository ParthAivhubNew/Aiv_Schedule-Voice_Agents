"""A register's scheduled update: one bad reply is tried again instead of failing the whole load, and a load that does fail alerts staff."""
import httpx
import pytest

from app.services import ai_errors
from app.services import data_source_connector as DC
from app.services import data_sources as DS


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    async def get(self, url):
        self.calls += 1
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r, request=httpx.Request("GET", url))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    async def instant(_s):
        return None

    monkeypatch.setattr(DC.asyncio, "sleep", instant)


async def test_a_timeout_or_a_server_error_is_tried_again_and_then_succeeds():
    c = FakeClient([httpx.ReadTimeout("slow"), 503, 200])
    resp = await DC._get_page(c, "https://x/y")
    assert resp.status_code == 200 and c.calls == 3


async def test_a_refused_key_is_not_retried():
    c = FakeClient([403])
    assert (await DC._get_page(c, "https://x/y")).status_code == 403 and c.calls == 1


async def test_it_gives_up_after_four_tries():
    c = FakeClient([503, 503, 503, 503])
    with pytest.raises(httpx.HTTPStatusError):
        await DC._get_page(c, "https://x/y")
    assert c.calls == DC.PAGE_TRIES


async def test_a_failed_update_alerts_staff(monkeypatch):
    seen = []

    async def fake(code, detail, **kw):
        seen.append((code, detail, kw))

    monkeypatch.setattr(ai_errors, "alert_staff", fake)
    await DS._alert_failed("Food Hygiene Ratings (FSA)", "dsr_1", "HTTP 503")
    assert seen and seen[0][0] == "DS-03" and "Food Hygiene" in seen[0][1] and seen[0][2]["ref"] == "dsr_1"
    assert "DS-03" in ai_errors.STAFF_CODES and "DS-02" in ai_errors.STAFF_CODES
