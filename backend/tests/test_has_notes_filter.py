from datetime import datetime

from app.models.models import BusinessActivity
from app.services import territory as T


def act(kind, note="", biz="b1"):
    return BusinessActivity(business_id=biz, kind=kind, note=note, at=datetime(2026, 12, 10, 9), by_id="u1", by_name="Sam")


def test_a_note_written_with_a_visit_or_letter_counts_for_has_notes():
    got = T.fold_activities([act("visit", "Owner away till Monday", "b1"), act("letter", "  ", "b2"), act("note", "Call back", "b3"), act("call", "", "b4")])
    assert {b: got[b]["noted"] for b in got} == {"b1": True, "b2": False, "b3": True, "b4": False}
