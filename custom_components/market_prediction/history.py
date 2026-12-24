"""Small bounded forecast journal. No raw provider history is persisted."""

from datetime import datetime
from itertools import pairwise

from .const import MARKETS, MODEL_VERSION, OPEN
from .model import MIN_REPORT, direction, pct, returns
from .sessions import morning_slot

MAX_SESSIONS = 756


def _snapshot(data):
    """Save only issued forecasts. Intraday updates cannot recreate an opening call."""
    return {
        "at": data["generated_at"],
        "model": data["model_version"],
        "symbol": data["symbol"],
        "targets": {
            target: value["direction"] for target, value in data["estimates"].items()
        },
    }


def _result(issued, actual):
    if not issued or not actual or actual == "FLAT":
        return None
    return "Correct" if issued == actual else "Incorrect"


class Journal:
    """Separate original, 07:45 and most recent observations for every session."""

    def __init__(self, records=None):
        self.records = {k: (records or {}).get(k, {}) for k in MARKETS}
        self.changed = False

    def observe(self, key, result, now: datetime, target):
        data = result.data
        records = self.records[key]
        session_id = data.get("session")
        if session_id and not data["proxy"]:
            row = records.setdefault(
                session_id, {"previous_session": data["previous_session"]}
            )
            current = _snapshot(data)
            row.setdefault("first", current)
            if morning_slot(now) and morning_slot(
                datetime.fromisoformat(data["generated_at"])
            ):
                row.setdefault("morning", current)
            row["latest"] = current
            self.changed = True
            if len(records) > MAX_SESSIONS:
                del records[min(records)]
        pending = {day for day, row in records.items() if "actual" not in row}
        if pending and result.completed:
            # Never score against the wrong previous close if the feed has a hole.
            for before, bar in pairwise(result.completed):
                day = bar.day.isoformat()
                if day not in pending:
                    continue
                row = records[day]
                if row["first"]["symbol"] != data["symbol"]:
                    continue
                if row["previous_session"] != before.day.isoformat():
                    continue
                row["actual"] = {
                    k: direction(v) for k, v in returns(before, bar).items()
                }
                self.changed = True

        self._attach(data, records, target)

    def _attach(self, data, records, target):
        """Expose compact summaries only. Keep the detailed journal out of Recorder."""
        if not records:
            return
        ordered = sorted(records)
        latest = records[ordered[-1]]
        data["last_forecast_session"] = ordered[-1]
        snapshot = latest["latest"]
        if target == OPEN and target not in snapshot["targets"]:
            snapshot = latest["first"]
        if target in snapshot["targets"]:
            data["last_prediction"] = snapshot["targets"][target]
            data["last_prediction_at"] = snapshot["at"]
        morning = latest.get("morning")
        if morning:
            data["morning_prediction"] = morning["targets"].get(target)
            data["morning_generated_at"] = morning["at"]
        finished = [(day, records[day]) for day in ordered if "actual" in records[day]]
        if not finished:
            return
        last_day, last = finished[-1]
        outcome = last["actual"][target]
        data["last_result_session"] = last_day
        data["last_actual"] = outcome
        data["last_morning_result"] = _result(
            last.get("morning", {}).get("targets", {}).get(target), outcome
        )
        data["last_revision_result"] = _result(
            last["latest"]["targets"].get(target), outcome
        )

        metrics = {}
        for label in ("morning", "latest"):
            calls = []
            for _, row in finished[-250:]:
                issued = row.get(label)
                if not issued or issued["model"] != MODEL_VERSION:
                    continue
                actual = row["actual"][target]
                predicted = issued["targets"].get(target)
                if predicted and actual != "FLAT":
                    calls.append((predicted, actual))
            metrics[label] = {"count": len(calls)}
            for size in (30, 90, 250):
                if len(calls) >= size >= MIN_REPORT:
                    sample = calls[-size:]
                    metrics[label][str(size)] = {
                        "accuracy": pct(sum(p == a for p, a in sample), size),
                        "always_up": pct(sum(a == "UP" for _, a in sample), size),
                    }
        data["recorded_performance"] = metrics
