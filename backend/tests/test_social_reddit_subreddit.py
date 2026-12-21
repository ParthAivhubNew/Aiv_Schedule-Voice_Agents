"""Reddit in schedules and the public API: the subreddit travels with the schedule and each post (no database)."""
from datetime import date
from types import SimpleNamespace

import pytest

from app.public_api import social as API
from app.public_api.core import ApiError
from app.services import schedule_engine as E
from app.services import social_publisher as P

TODAY = date(2026, 12, 21)


def _sched(**kw):
    base = {"name": "Tips", "plan": "Bookkeeping tips", "channels": ["reddit"], "frequency": "once", "date": "2026-12-28",
            "time": "10:00"}
    base.update(kw)
    return base


def test_valid_subreddit():
    assert P.valid_subreddit("r/smallbusiness") == "smallbusiness"
    assert P.valid_subreddit("/r/UKPersonalFinance/") == "UKPersonalFinance"
    assert P.valid_subreddit("") == ""
    with pytest.raises(ValueError):
        P.valid_subreddit("not a sub!")


def test_schedule_needs_and_keeps_the_subreddit():
    with pytest.raises(ValueError, match="subreddit"):
        E.clean(_sched(), TODAY)
    out = E.clean(_sched(subreddit="r/smallbusiness"), TODAY)
    assert out["channel_options"] == {"reddit": {"subreddit": "smallbusiness"}}
    assert E.clean(_sched(channels=["linkedin"]), TODAY)["channel_options"] == {}


def test_schedule_view_shows_the_subreddit():
    s = SimpleNamespace(id="s1", theme="Tips", focus="", channels=["reddit"], frequency="once", pattern=None, time="10:00",
                        weekday="", month_day=None, custom_dates=[], date_topics={}, start_date="2026-12-28",
                        end_date="2026-12-28", make_image=True, approver_emails=[], result_emails=[], retry_count=1,
                        retry_delay_min=5, status="ended", ended_reason=None,
                        channel_options={"reddit": {"subreddit": "smallbusiness"}})
    assert E.schedule_dict(s, TODAY)["subreddit"] == "smallbusiness"


def test_api_reddit_posts_need_a_subreddit():
    with pytest.raises(ApiError) as err:
        API._reddit_options(["reddit"], None)
    assert err.value.code == "subreddit_required"
    with pytest.raises(ApiError) as err:
        API._reddit_options(["reddit"], "bad name!")
    assert err.value.code == "invalid_subreddit"
    assert API._reddit_options(["reddit", "linkedin"], "r/smallbusiness") == {"reddit": {"subreddit": "smallbusiness"}}
    assert API._reddit_options(["linkedin"], None) is None
    kept = API._reddit_options(["reddit"], None, {"reddit": {"subreddit": "a_b", "flair": "Tip"}})
    assert kept == {"reddit": {"subreddit": "a_b", "flair": "Tip"}}


def test_api_lists_reddit_and_keeps_telegram_out_of_partner_connect():
    assert "reddit" in API.CHANNELS
    assert "telegram" not in [p for p, _ in API.CHANNEL_PROVIDERS]
