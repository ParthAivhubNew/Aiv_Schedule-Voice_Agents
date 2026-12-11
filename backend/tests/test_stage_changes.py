"""Every change of a saved company's stage is written to its timeline with from, to and who or what made it."""


async def test_every_stage_change_is_written_with_from_to_and_who(monkeypatch):
    from types import SimpleNamespace

    from app.services import connections as C

    written = []

    async def fake_record(db, kind, **kw):
        written.append((kind, kw))

    monkeypatch.setattr(C, "record_event", fake_record)
    lead = SimpleNamespace(id="la_1", registry_id="", stage="new")
    assert await C.change_stage(None, lead, "contacted", via="call") is True
    assert await C.change_stage(None, lead, "contacted", via="call") is False
    assert await C.change_stage(None, lead, "interested", via="manual", by_name="Parth", note="liked it") is True
    assert lead.stage == "interested" and len(written) == 2
    assert written[0][1]["summary"] == "Moved to contacted (was new) · after a call"
    assert written[1][1]["summary"].startswith("Moved to interested (was contacted) · by Parth")
    assert written[1][1]["detail"]["stage_from"] == "contacted" and written[1][1]["detail"]["by"] == "Parth"
