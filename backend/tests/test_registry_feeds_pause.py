import pytest

from app.services import registry_feeds as RF


@pytest.mark.asyncio
async def test_pause_orphaned_jobs_only_pauses_active_one_off_jobs(monkeypatch):
    state = {
        "psc": {"status": "running", "parts": 33, "parts_done": 10},
        "onspd": {"status": "idle"},
        "accounts": {"status": "done"},
        "ch_companies": {"status": "running"},
    }
    patched = []

    async def fake_get_state():
        return state

    async def fake_patch_state(feed, **fields):
        patched.append((feed, fields))

    monkeypatch.setattr(RF, "get_state", fake_get_state)
    monkeypatch.setattr(RF, "patch_state", fake_patch_state)

    paused = await RF.pause_orphaned_jobs()

    assert paused == ["psc"]
    assert patched == [("psc", {"status": "paused", "note": "Paused on server restart — click to resume."})]
