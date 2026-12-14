from datetime import datetime, timedelta

from app.services import team_activity as TA

NOW = datetime(2026, 12, 4, 12, 0)


def row(**kw):
    base = dict(contacted=0, email_permissions=0, follow_ups_overdue=0, last_activity=None, created_at=NOW - timedelta(days=60))
    base.update(kw)
    return base


def test_someone_set_up_this_week_is_just_set_up_not_flagged_for_support():
    rows = [row(created_at=NOW - timedelta(days=1))]
    TA.badges(rows, NOW)
    assert rows[0]["badges"] == ["new"]


def test_an_established_advisor_with_nothing_logged_shows_no_activity_yet():
    rows = [row()]
    TA.badges(rows, NOW)
    assert rows[0]["badges"] == ["new"]
    assert TA.BADGES["new"]["label"] == "No activity yet"


def test_an_advisor_with_low_stale_activity_still_needs_support():
    rows = [row(contacted=1, last_activity=NOW - timedelta(days=8)), row(contacted=5, last_activity=NOW)]
    TA.badges(rows, NOW)
    assert rows[0]["badges"] == ["support"]


def test_a_new_advisor_with_a_mountain_of_overdue_follow_ups_is_still_flagged():
    rows = [row(created_at=NOW - timedelta(days=1), follow_ups_overdue=9)]
    TA.badges(rows, NOW)
    assert "support" in rows[0]["badges"]


def test_an_advisor_logging_recently_is_on_track():
    rows = [row(last_activity=NOW - timedelta(days=1))]
    TA.badges(rows, NOW)
    assert rows[0]["badges"] == ["on_track"]


def test_the_column_is_last_signed_in_not_last_active():
    assert "Last signed in" in TA.CSV_HEADER and "Last active" not in TA.CSV_HEADER
