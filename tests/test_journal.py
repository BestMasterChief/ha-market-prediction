"""No retrospective changes to a morning prediction."""

from datetime import datetime, timedelta

from custom_components.market_prediction.analysis import Result
from custom_components.market_prediction.const import DAILY, MODEL_VERSION
from custom_components.market_prediction.history import Journal
from custom_components.market_prediction.model import Bar
from custom_components.market_prediction.sessions import UTC

AT = datetime(2026, 12, 24, 7, 45, 30, tzinfo=UTC)
DAY = AT.date()
PREV = DAY - timedelta(days=1)


def snapshot(now=AT, direction="UP"):
    return Result(
        {
            "generated_at": now.isoformat(),
            "model_version": MODEL_VERSION,
            "session": DAY.isoformat(),
            "symbol": "^FTSE",
            "proxy": False,
            "previous_session": PREV.isoformat(),
            "estimates": {DAILY: {"direction": direction}},
        }
    )


def closed(before=PREV, price=98):
    return Result(
        {"symbol": "^FTSE"},
        (Bar(before, 101, 100, 103, 99), Bar(DAY, 101, price, 103, 97)),
    )


def test_original_does_not_flip_at_midday_or_on_repeat():
    book = Journal()
    book.observe("ftse100", snapshot(), AT, DAILY)
    for delta in (timedelta(minutes=3), timedelta(hours=4)):
        now = AT + delta
        book.observe("ftse100", snapshot(now, "DOWN"), now, DAILY)
    done = closed()
    book.observe("ftse100", done, AT + timedelta(hours=6), DAILY)
    data = done.data
    assert data["morning_prediction"] == "UP"
    assert data["last_prediction"] == "DOWN"
    assert data["last_morning_result"] == "Incorrect"
    assert data["last_revision_result"] == "Correct"
    assert data["recorded_performance"]["morning"] == {"count": 1}


def test_missing_previous_session_keeps_outcome_pending():
    book = Journal()
    book.observe("ftse100", snapshot(), AT, DAILY)
    done = closed(before=PREV - timedelta(days=1))
    book.observe("ftse100", done, AT + timedelta(hours=6), DAILY)
    assert "last_morning_result" not in done.data
    assert "actual" not in book.records["ftse100"][DAY.isoformat()]


def test_late_run_does_not_invent_missing_morning_and_ties_are_unscored():
    now = AT + timedelta(minutes=10)
    book = Journal()
    book.observe("ftse100", snapshot(now), now, DAILY)
    done = closed(price=100)
    book.observe("ftse100", done, now + timedelta(hours=6), DAILY)
    assert "morning_prediction" not in done.data
    assert done.data["last_actual"] == "FLAT"
    assert done.data["recorded_performance"]["latest"]["count"] == 0
