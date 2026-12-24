"""Cross-exchange clocks and the dedicated UK morning run."""

from datetime import datetime, timedelta

import pytest

from custom_components.market_prediction.sessions import (
    CLOSED,
    HOLIDAY,
    LIVE,
    PRE,
    UTC,
    WEEKEND,
    morning_slot,
    next_update,
    window,
)


@pytest.mark.parametrize(
    "market, stamp, status",
    [
        ("LSE", "2026-12-24T12:29", LIVE),
        ("LSE", "2026-12-24T12:30", CLOSED),
        ("NYSE", "2026-12-24T13:00", PRE),
        ("NYSE", "2026-12-24T18:00", CLOSED),
        ("LSE", "2026-12-25T08:00", HOLIDAY),
        ("LSE", "2026-12-26T08:00", WEEKEND),
        ("LSE", "2026-12-28T12:00", HOLIDAY),
        ("NYSE", "2026-12-28T15:00", LIVE),
        ("CMEGlobex_Gold", "2026-12-27T22:59", WEEKEND),
        ("CMEGlobex_Gold", "2026-12-27T23:01", LIVE),
        ("CMEGlobex_CL", "2026-12-24T18:46", CLOSED),
        ("NYSE", "2026-03-16T13:45", LIVE),
        ("LSE", "2026-03-16T07:45", PRE),
        ("LSE", "2026-07-14T07:45", LIVE),
    ],
)
def test_states(market, stamp, status):
    assert (
        window(market, datetime.fromisoformat(stamp).replace(tzinfo=UTC)).status
        == status
    )


def test_sunday_session_uses_monday_and_skips_christmas():
    period = window("CMEGlobex_Silver", datetime(2026, 12, 27, 23, 20, tzinfo=UTC))
    assert period.session.day.isoformat() == "2026-12-28"
    assert period.previous.day.isoformat() == "2026-12-24"


@pytest.mark.parametrize("month,hour", [(7, 6), (12, 7)])
def test_uk_schedule_independent_of_server_zone(month, hour):
    moment = datetime(2026, month, 14, hour, 44, tzinfo=UTC)
    event = next_update(moment)
    assert event.hour == hour and event.minute == 45
    assert morning_slot(event)
    assert not morning_slot(event + timedelta(minutes=10))
    assert next_update(event) > event


def test_us_schedule_handles_different_dst_weeks():
    event = next_update(datetime(2026, 3, 16, 13, 14, tzinfo=UTC))
    assert (event.hour, event.minute) == (13, 15)
