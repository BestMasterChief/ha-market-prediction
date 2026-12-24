"""Render the notification and dashboard with synthetic entity states."""

from datetime import UTC, datetime
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 24, 7, 55, tzinfo=UTC)


def render(text, **override):
    attributes = {
        "session": "2026-12-24",
        "generated_at": NOW.replace(minute=45).isoformat(),
        "stale": False,
        "market_status": "Pre-market",
        **override,
    }

    def timestamp(value, default=0):
        if not value:
            return default
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        return value.timestamp()

    return (
        Environment(undefined=StrictUndefined)
        .from_string(text)
        .render(
            now=lambda: NOW,
            as_timestamp=timestamp,
            today_at=lambda t: NOW.replace(minute=45),
            state_attr=lambda _, k: attributes.get(k),
            states=lambda _: "UP",
            has_value=lambda _: True,
        )
    )


def test_notification_does_not_reuse_old_or_missing_values():
    text = (ROOT / "examples/morning-message.jinja").read_text(encoding="utf-8")
    assert render(text).strip().splitlines() == [
        "FTSE 100 — UP",
        "S&P 500 — UP",
        "Gold — UP",
    ]
    assert "UP" not in render(text, generated_at=NOW.replace(minute=12).isoformat())
    assert "UP" not in render(text, generated_at=None)
    assert "UP" not in render(text, session="2026-12-23")
    assert "Market holiday" in render(text, market_status="Market holiday")
    assert "Stale data" in render(text, stale=True, data_status="Stale data")


def test_dashboard_handles_absent_metrics_and_zero_values():
    card = yaml.safe_load(
        (ROOT / "examples/dashboard.yaml").read_text(encoding="utf-8")
    )
    assert card["type"] == "markdown"
    assert "None" not in render(card["content"])
    table = render(
        card["content"],
        recorded_performance={"morning": {"90": {"accuracy": 0}}},
        strength=0,
    )
    assert "| 0 | 0%" in table


def test_comparison_examples_are_fresh_and_per_target():
    card = yaml.safe_load(
        (ROOT / "examples/comparison.yaml").read_text(encoding="utf-8")
    )
    notification = (ROOT / "examples/comparison-message.jinja").read_text(
        encoding="utf-8"
    )
    assert card["type"] == "markdown"
    assert "None" not in render(card["content"])
    assert "UP" not in render(notification)
    target = "open_vs_previous_close"
    attrs = dict(
        morning_comparison={
            target: {
                "direction": "DOWN",
                "baseline": "UP",
                "method": "move",
                "selected": True,
            }
        },
        last_forecast_session="2026-12-24",
        morning_generated_at=NOW.replace(minute=45).isoformat(),
        comparison_performance={
            "morning": {target: {"accuracy": 0, "count": 31, "baseline_accuracy": 75}}
        },
    )
    text = render(card["content"], **attrs)
    assert "UP | DOWN ★" in text and "75%" in text and "0%" in text
    message = render(notification, **attrs)
    assert "S&P open — DOWN (filter passed)" in message
    assert "S&P close — No fresh comparison" in message
    assert "DOWN" not in render(notification, **attrs, stale=True)
    attrs["last_forecast_session"] = "2026-12-23"
    assert "DOWN" not in render(notification, **attrs)
