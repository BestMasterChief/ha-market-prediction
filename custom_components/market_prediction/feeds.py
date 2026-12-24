"""Small, optional public price requests for direction comparisons.

Dates on daily observations are exchange-local. Intraday keys are the *ends* of
complete five-minute bars, converted to UTC. No account or API key is needed.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

from .const import BASELINE, CONF_EXTENDED, CONF_MODE, CONF_WEEKEND
from .sessions import LIVE, MAX_DELAY, PRE, WEEKEND, london_time, morning_slot

FIVE = timedelta(minutes=5)
BUFFER = timedelta(minutes=15)
UK = ZoneInfo("Europe/London")
NY = ZoneInfo("America/New_York")
VOL = {"sp500": "^VIX", "gold": "^GVZ", "silver": "^VXSLV", "oil": "^OVX"}
MACRO = {
    "NQ": "NQ=F",
    "Sterling": "GBPUSD=X",
    "Euro": "EURUSD=X",
    "EuroSterling": "EURGBP=X",
    "Yen": "JPY=X",
    "Treasury": "ZN=F",
    "Oil": "CL=F",
    "Brent": "BZ=F",
    "Copper": "HG=F",
    "Gold": "GC=F",
    "Silver": "SI=F",
}
ENERGY = {"Gas": "NG=F", "Gasoline": "RB=F", "Heating": "HO=F"}
HK = {"HSBA": "0005.HK", "STAN": "2888.HK", "PRU": "2378.HK"}


@dataclass(frozen=True, slots=True)
class Candle:
    opening: float
    close: float
    volume: float = 0


@dataclass(slots=True)
class Tape:
    symbol: str
    intraday: dict[datetime, Candle] = field(default_factory=dict)
    daily: dict[date, Candle] = field(default_factory=dict)
    confirmed: datetime | None = None

    def recent(self, now: datetime):
        # Use the source timestamp for age, plus a full bar and a publication margin.
        for offset in (15, 20, 25, 30):
            end = now.replace(
                minute=now.minute // 5 * 5, second=0, microsecond=0
            ) - timedelta(minutes=offset)
            if end - FIVE >= now - MAX_DELAY and end in self.intraday:
                return end, self.intraday[end]
        return None


@dataclass(frozen=True, slots=True)
class Request:
    symbol: str
    interval: str = "5m"
    period: str = "5d"


def contract(day: date) -> str:
    """Use a single dated ES contract on both sides of the overnight move.

    Prefer the next quarterly expiry from Monday of the third-Friday week.
    """
    for year in (day.year, day.year + 1):
        for month, code in [(3, "H"), (6, "M"), (9, "U"), (12, "Z")]:
            start = date(year, month, 1)
            friday = start + timedelta(days=(4 - start.weekday()) % 7 + 14)
            if day < friday - timedelta(days=4):
                return f"ES{code}{year % 100:02d}.CME"
    raise ValueError("Missing quarterly expiry")


def roll_risk(day):
    return day.month in (3, 6, 9, 12) and 7 <= day.day <= 22


def us_slot(now):
    ny = now.astimezone(NY)
    return ny.weekday() < 5 and time(9, 15) <= ny.time() < time(9, 30)


def plan(periods, now, options, need_outcome=False):
    """Deduplicate requests. Bulk inputs are only used for the London morning run."""
    if options[CONF_MODE] == BASELINE:
        return {}
    requests = {}
    early = morning_slot(now)
    extended = early and options[CONF_EXTENDED]
    sp = periods["sp500"]
    uk = periods["ftse100"]
    pre = sp.status == PRE
    metals = [
        k for k in ("gold", "silver", "oil") if periods[k].status == LIVE and early
    ]
    if pre or (extended and metals):
        day = sp.session.day if pre else london_time(now).date()
        requests["ES"] = Request(contract(day))
        # A continuous series is only a backup, never used across rollover risk.
        if pre and not any(roll_risk(d) for d in (day, sp.previous.day)):
            requests["continuous"] = Request("ES=F")
    for k in (["sp500"] if pre else []) + metals:
        requests[VOL[k]] = Request(VOL[k], "1d", "1mo")
    if extended and (pre or metals):
        for label, sym in MACRO.items():
            if pre or label not in ("NQ", "EuroSterling"):
                requests[sym] = Request(sym)
        if "oil" in metals:
            for sym in ENERGY.values():
                requests[sym] = Request(sym)
    if extended and uk.status == PRE:
        for sym in ("F100.AX", "RIO.AX", "RIO.L", "HSBA.L", "PRU.L", "STAN.L"):
            requests[sym] = Request(sym, "1d", "1mo")
        for sym in ("^HSI", "HKDGBP=X", "GBPUSD=X", "EWU", *HK.values()):
            requests[sym] = Request(sym)
        requests["AUDGBP=X"] = Request("AUDGBP=X", "5m", "1mo")
    if need_outcome and (uk.status != WEEKEND or options[CONF_WEEKEND]):
        requests["^FTSE"] = Request("^FTSE")
    return requests


def decode(req, frame, meta, now):
    """Normalise provider data. Fail closed on ambiguous intraday timestamps."""
    if frame is None or frame.empty or frame.index.has_duplicates:
        raise ValueError("Missing or duplicate prices")
    tape = Tape(req.symbol)
    daily = req.interval == "1d"
    if not daily and frame.index.tz is None:
        raise ValueError("Missing timezone")
    for row in frame.itertuples():
        close = float(row.Close)
        opening = float(row.Open)
        if not (isfinite(close) and close > 0 and isfinite(opening) and opening > 0):
            continue
        volume = float(getattr(row, "Volume", 0))
        candle = Candle(
            opening, close, volume if isfinite(volume) and volume > 0 else 0
        )
        if daily:
            day = row.Index.date()
            if day in tape.daily:
                raise ValueError("Duplicate day")
            tape.daily[day] = candle
        else:
            start = row.Index.to_pydatetime().astimezone(UTC)
            if start.second or start.microsecond or start.minute % 5:
                continue
            end = start + FIVE
            if end <= now - BUFFER:
                tape.intraday[end] = candle
    stamp = meta.get("regularMarketTime")
    if isinstance(stamp, (int, float)):
        stamp = datetime.fromtimestamp(stamp, UTC)
    if isinstance(stamp, datetime) and stamp.tzinfo and stamp <= now:
        tape.confirmed = stamp.astimezone(UTC)
    return tape


def fetch(req: Request, now: datetime) -> Tape:
    import yfinance as yf

    ticker = yf.Ticker(req.symbol)
    frame = ticker.history(
        period=req.period, interval=req.interval, timeout=6, auto_adjust=False
    )
    meta = (
        ticker.history_metadata
        if req.symbol.endswith(".AX") and frame is not None and not frame.empty
        else {}
    )
    return decode(req, frame, meta or {}, now)
