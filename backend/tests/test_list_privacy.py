"""Lists are private to the person who made them; admins see all (api/lead_lists.py). The rules themselves, without a database."""
from app.api.lead_lists import _can_see, _owned, _stamp

ASHA = {"id": "u2", "name": "Asha Patel", "username": "asha", "admin": False}
ADMIN = {"id": "u1", "name": "Priya Shah", "username": "priya", "admin": True}


def test_a_list_is_owned_by_id():
    assert _owned({"owner_id": "u2", "owner": "Asha Patel"}, ASHA)
    assert not _owned({"owner_id": "u3", "owner": "Asha Patel"}, ASHA)  # same name, another person: the id wins


def test_an_older_list_is_never_matched_by_name():
    # two people can share a display name, so a list that has only a maker's name is nobody's until an admin assigns it
    assert not _owned({"owner": "asha patel"}, ASHA)
    assert not _owned({"owner": "Asha"}, ASHA)
    assert not _can_see({"owner": "Asha Patel"}, ASHA)
    assert _can_see({"owner": "Asha Patel"}, ADMIN)


def test_a_list_with_no_maker_is_for_admins_only():
    nobody = {"id": "l1", "name": "Mystery"}
    assert not _can_see(nobody, ASHA)
    assert _can_see(nobody, ADMIN)


def test_people_see_their_own_and_admins_see_all():
    theirs = {"owner_id": "u3"}
    assert not _can_see(theirs, ASHA)
    assert _can_see(theirs, ADMIN)
    assert _can_see({"owner_id": "u2"}, ASHA)


def test_no_person_behind_the_call_means_nothing_is_hidden():
    assert _can_see({"owner_id": "u3"}, None)
    assert _owned({"owner_id": "u3"}, None)


def test_a_new_list_is_stamped_with_its_maker_and_both_dates():
    s = _stamp(ASHA)
    assert s["owner_id"] == "u2" and s["owner"] == "Asha Patel"
    assert s["created_at"] == s["updated_at"]
    assert _stamp(None, "Fallback")["owner"] == "Fallback"


def test_lists_with_no_maker_go_to_the_administrator_and_names_stay_unique():
    from app.core.migrations import give_ownerless_lists

    lists = [
        {"id": "a", "name": "Old one", "owner": "", "owner_id": ""},
        {"id": "b", "name": "Mine", "owner": "Parth", "owner_id": "op_me"},
        {"id": "c", "name": "mine", "owner": "", "owner_id": ""},  # same name as one the administrator already has: left as it is
        {"id": "d", "name": "Asha's", "owner": "Asha", "owner_id": "op_asha"},
    ]
    assert give_ownerless_lists(lists, "op_me", "Parth") == 1
    assert lists[0]["owner_id"] == "op_me" and lists[0]["owner"] == "Parth"
    assert lists[2]["owner_id"] == "" and lists[3]["owner_id"] == "op_asha"
    assert give_ownerless_lists(lists, "op_me", "Parth") == 0  # a second run changes nothing
