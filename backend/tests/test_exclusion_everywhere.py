"""The helpers the call gate, mail sends and the public API use to ask the exclusion list (services/org_rules). Only the paths that need no database."""
import asyncio

from app.services import org_rules as O


def test_nothing_to_ask_means_no_database_and_no_block():
    assert asyncio.run(O.number_excluded(None, "123")) is False
    assert asyncio.run(O.number_excluded(None, "")) is False
    assert asyncio.run(O.emails_excluded(None, [])) == []
    assert asyncio.run(O.emails_excluded(None, ["", "  "])) == []
    assert asyncio.run(O.accounts_excluded(None, [])) == set()


def test_with_no_rules_nothing_is_excluded(monkeypatch):
    async def off(db):
        return False

    monkeypatch.setattr(O, "_rules_on", off)
    assert asyncio.run(O.number_excluded(None, "02081509227")) is False
    assert asyncio.run(O.emails_excluded(None, ["a@b.co"])) == []
    assert asyncio.run(O.accounts_excluded(None, ["acc_1"])) == set()
