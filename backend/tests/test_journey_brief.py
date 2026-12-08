"""The email campaign page shows the short name as its title and keeps the typed prompt as its Brief (error 43)."""
from app.services import journeys as J

PROMPT = "introduce myself as Hemant Mehta who is Membership advisor for the Federation and invite them to a call"


def test_a_prompt_saved_as_the_name_gets_a_short_title():
    assert J.tidy_name(PROMPT) == "Introduction · Hemant Mehta"
    assert J.tidy_name("Spring offer") == "Spring offer"  # a name someone chose is left alone


async def test_the_detail_view_carries_the_short_name_and_the_prompt_as_brief(db, monkeypatch):
    from types import SimpleNamespace

    camp = SimpleNamespace(id="c1", name=PROMPT, goal="", status="draft", template_key="", created_at=None, exit_rules={})

    async def none(*a, **k):
        return 0

    async def results(*a, **k):
        return {}

    monkeypatch.setattr(J, "results", results)

    class Db:
        async def execute(self, *a, **k):
            return SimpleNamespace(scalar=lambda: 0)

    out = await J.summary(Db(), camp, "org", full=False)
    assert out["name"] == "Introduction · Hemant Mehta" and out["brief"] == PROMPT
    camp.name = "Spring offer"
    assert (await J.summary(Db(), camp, "org", full=False))["brief"] == ""
