"""Small bounded forecast journal. No raw provider history is persisted."""

from datetime import date, datetime, timedelta
from itertools import pairwise

from .const import DAILY, EARLY, MARKETS, MODEL_VERSION, OPEN, TRIAL_VERSION
from .feeds import BUFFER, us_slot
from .model import MIN_REPORT, direction, pct, returns
from .sessions import morning_slot
from .signals import stamp

MAX_SESSIONS = 756


def _snapshot(data):
    """Save only issued forecasts. Intraday updates cannot recreate an opening call."""
    snap = {
        "at": data["generated_at"],
        "model": data["model_version"],
        "symbol": data["symbol"],
        "targets": {
            target: value["direction"] for target, value in data["estimates"].items()
        },
    }

    if "comparison" in data:
        snap["session"] = data["session"]
        snap["trial_model"] = data["comparison_model"]
        snap["comparison"] = {
            target: {
                k: v
                for k, v in trial.items()
                if k
                in (
                    "direction",
                    "baseline",
                    "method",
                    "selected",
                    "source",
                    "filter",
                    "sample_at",
                    "sample_end",
                    "reference_at",
                    "filter_as_of",
                    "reason",
                    "target_time",
                )
            }
            for target, trial in data["comparison"].items()
        }
    return snap


def _result(issued, actual):
    if not issued or not actual or actual == "FLAT":
        return None
    return "Correct" if issued == actual else "Incorrect"


def _measure(calls):
    """Score actual moving sessions only, including abstentions as misses."""
    n = len(calls)
    stats = {"count": n}
    if n < MIN_REPORT:
        return stats
    stats["accuracy"] = pct(sum(t["direction"] == a for t, a in calls), n)
    stats["always_up"] = pct(sum(a == "UP" for _, a in calls), n)
    for side in ("UP", "DOWN"):
        same = [actual for trial, actual in calls if trial["direction"] == side]
        stats[side.lower() + "_calls"] = len(same)
        stats[side.lower() + "_accuracy"] = pct(same.count(side), len(same))
    return stats


def _compare(rows, label, target):
    calls = []
    for row in rows:
        issued = row.get(label, {})
        if issued.get("trial_model") != TRIAL_VERSION:
            continue
        trial = issued.get("comparison", {}).get(target)
        actual = (
            row.get("early_actual")
            if target == EARLY
            else row.get("actual", {}).get(target)
        )
        if trial and trial.get("direction") and actual in ("UP", "DOWN"):
            calls.append((trial, actual))
    calls = calls[-250:]
    summary = _measure(calls)
    summary["fallback_count"] = sum(t["method"] == "fallback" for t, _ in calls)
    if len(calls) >= MIN_REPORT and target != EARLY:
        summary["baseline_accuracy"] = pct(
            sum(t["baseline"] == a for t, a in calls), len(calls)
        )
    selected = [(t, a) for t, a in calls if t.get("selected") is True]
    summary["selected"] = _measure(selected)
    summary["selected_coverage"] = pct(len(selected), len(calls))
    return summary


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
            if (
                key == "sp500"
                and OPEN in current.get("comparison", {})
                and us_slot(now)
                and us_slot(datetime.fromisoformat(data["generated_at"]))
            ):
                row.setdefault("us_preopen", current)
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
        self._trials(data, records, ordered)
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
                if not issued or issued["model"] != data.get(
                    "model_version", MODEL_VERSION
                ):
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

    def pending_early(self, now):
        """Only request a five-minute close if the distinct UK forecast was issued."""
        for day, row in self.records["ftse100"].items():
            if "early_actual" in row or not row.get("morning", {}).get(
                "comparison", {}
            ).get(EARLY, {}).get("direction"):
                continue
            end = stamp(date.fromisoformat(day), 8, 5)
            if end + BUFFER <= now < end + timedelta(days=7):
                yield row, end

    def reconcile_early(self, result, tape, now):
        if not tape or tape.symbol != "^FTSE" or result.data.get("symbol") != "^FTSE":
            return
        closes = {b.day.isoformat(): b.close for b in result.completed}
        for row, end in self.pending_early(now):
            bar = tape.intraday.get(end)
            prior = closes.get(row["previous_session"])
            if prior and bar:
                row["early_actual"] = direction(bar.close - prior)
                self.changed = True

    def _trials(self, data, records, ordered):
        rows = [records[k] for k in ordered]
        latest = rows[-1]
        metrics = {}
        for label in ("morning", "us_preopen"):
            current = latest.get(label, {})
            if current.get("comparison"):
                data[label + "_comparison"] = current["comparison"]
                data[label + "_generated_at"] = current["at"]
            comparisons = {}
            for target in (OPEN, DAILY, EARLY):
                scores = _compare(rows, label, target)
                if scores["count"]:
                    comparisons[target] = scores
            if comparisons:
                metrics[label] = comparisons
        if metrics:
            data["comparison_performance"] = metrics
        for row in reversed(rows):
            if "early_actual" in row:
                data["last_0805_actual"] = row["early_actual"]
                data["last_0805_session"] = row["morning"]["session"]
                data["last_0805_result"] = _result(
                    row["morning"]["comparison"][EARLY]["direction"],
                    row["early_actual"],
                )
                break
