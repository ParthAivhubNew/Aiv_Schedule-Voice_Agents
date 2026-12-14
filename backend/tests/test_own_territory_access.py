import pytest

from app.services import team_activity as TA
from app.services import territory as T


class NoRows:
    async def execute(self, *_a, **_k):
        return self

    def scalars(self):
        return self

    def first(self):
        return None


async def test_someone_who_is_not_an_admin_cannot_open_another_advisors_territory():
    with pytest.raises(T.TerritoryProblem) as err:
        await T.resolve(NoRows(), {"operator_id": "me", "org_id": "o1", "is_admin": False}, "someone_else")
    assert err.value.status == 403


def test_nobody_writes_in_a_territory_that_is_not_their_own():
    with pytest.raises(TA.ViewOnly):
        TA.write_guard({"operator_id": "me", "is_admin": True}, {"own": False, "name": "Sam", "operator_id": "sam"})
    TA.write_guard({"operator_id": "me", "is_admin": False}, {"own": True})


async def test_the_entries_behind_a_card_need_a_known_card():
    with pytest.raises(TA.TeamProblem) as err:
        await TA.items(NoRows(), {"operator_id": "me", "org_id": "o1"}, "everything")
    assert err.value.status == 400


def test_the_entries_route_is_open_to_any_signed_in_person():
    from app.core import permissions as P
    assert P.required("/team/activity/items", "GET") is None
