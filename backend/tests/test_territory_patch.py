"""One action changes just that business in the kept territory list: its tiles, the counts and its place in the order."""
import asyncio
from datetime import date

from app.services import contact_rules as CR
from app.services import territory as T

TODAY = date(2026, 12, 4)


def _channels(email_ok, dnc=False):
    ok, no = {"state": CR.YES, "reason": ""}, {"state": CR.NO, "reason": CR.DNC if dnc else "No"}
    if dnc:
        return {c: dict(no) for c in CR.CHANNELS}
    return {"call": dict(no), "email": dict(ok if email_ok else no), "visit": dict(no), "post": dict(no)}


def _row(i, name, fit, email_ok, dnc=False):
    f = {"id": i, "name": name, "fit_raw": fit, "incorporated_on": None, "new_director_on": ""}
    return f, {"email_ok": email_ok, "dnc": dnc}


def test_patch_moves_one_business_without_working_out_the_rest(monkeypatch):
    rows = {r[0]["id"]: r for r in (_row("a", "Alpha", 9, True), _row("b", "Beta", 5, True), _row("c", "Gamma", 1, False))}

    async def fake_rows(db, org, snap_id, q="", ids=None):
        return [rows[i] for i in (ids if ids is not None else rows)]

    monkeypatch.setattr(T, "snapshot_rows", fake_rows)
    monkeypatch.setattr(T, "decide_one", lambda f, o: _channels(o["email_ok"], o["dnc"]))
    monkeypatch.setattr(T, "activity_tiles", lambda o: set())

    out = asyncio.run(T._compute(None, "org", "snap", "", "", TODAY, False))
    T._LISTS.clear()
    T._LISTS[("org", "snap")] = (0.0, out)
    assert out["order"] == ["a", "b", "c"] and out["counts"]["email"] == 2

    rows["a"] = _row("a", "Alpha", 9, False, dnc=True)  # a do-not-contact is logged on Alpha
    asyncio.run(T.patch(None, "org", ["a"]))

    assert out["order"] == ["b", "c", "a"]  # do-not-contact goes last
    assert out["counts"]["email"] == 1 and "email" not in out["tiles"]["a"]
    full = asyncio.run(T._compute(None, "org", "snap", "", "", TODAY, False))
    assert full["order"] == out["order"] and full["counts"] == out["counts"] and full["tiles"] == out["tiles"]
    T._LISTS.clear()
