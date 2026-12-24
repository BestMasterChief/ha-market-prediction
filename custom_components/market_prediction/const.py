"""Stable identity and user-facing options for Market Prediction System."""

from dataclasses import dataclass

DOMAIN = "market_prediction"
NAME = "Market Prediction System"
VERSION = "3.1.0b1"
MODEL_VERSION = "session-v1"
TRIAL_VERSION = "overnight-v1"
EARLY = "ftse_0805_vs_previous_close"
CONF_MODE = "forecast_mode"
CONF_EXTENDED = "extended_sources"
BASELINE = "baseline"
COMPARE = "compare"
ENHANCED = "enhanced"
CONF_INTERVAL = "update_interval"
CONF_WEEKEND = "enable_weekend_analysis"
CONF_THRESHOLD = "confidence_threshold"
CONF_TARGET = "headline_target"
CONF_HISTORY = "save_forecast_history"
CONF_PROXY = "allow_proxy_fallback"
CONF_SCHEDULE = "scheduled_updates"
OPEN = "open_vs_previous_close"
DAILY = "close_vs_previous_close"
INTRADAY = "close_vs_open"
TARGETS = (OPEN, DAILY, INTRADAY)
DEFAULTS = {
    CONF_MODE: COMPARE,
    CONF_EXTENDED: True,
    CONF_INTERVAL: 3,
    CONF_WEEKEND: True,
    CONF_THRESHOLD: 50,
    CONF_TARGET: DAILY,
    CONF_HISTORY: False,
    CONF_PROXY: True,
    CONF_SCHEDULE: True,
}


@dataclass(frozen=True, slots=True)
class Market:
    symbol: str
    calendar: str
    name: str
    prediction_id: str
    signal_name: str
    currency: str = "USD"
    proxy: str | None = None

    @property
    def prediction_name(self):
        return f"{self.name} Prediction"


# Keep the 3.0.0 identifiers exactly, including the inconsistent historical prefixes.
MARKETS = {
    "sp500": Market(
        "^GSPC",
        "NYSE",
        "S&P 500",
        "market_prediction_s_p_500_prediction",
        "S&P 500",
        proxy="SPY",
    ),
    "ftse100": Market(
        "^FTSE",
        "LSE",
        "FTSE 100",
        "market_prediction_ftse_100_prediction",
        "FTSE 100",
        "GBP",
        "EWU",
    ),
    "gold": Market(
        "GC=F", "CMEGlobex_Gold", "Gold Futures", "market_prediction_gold", "Gold"
    ),
    "silver": Market(
        "SI=F",
        "CMEGlobex_Silver",
        "Silver Futures",
        "market_prediction_silver",
        "Silver",
    ),
    "oil": Market("CL=F", "CMEGlobex_CL", "Crude Oil", "market_prediction_oil", "Oil"),
}
