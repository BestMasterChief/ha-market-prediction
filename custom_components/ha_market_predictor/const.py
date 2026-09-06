"""Constants for Market Prediction System."""
from datetime import timedelta
DOMAIN="market_prediction"
PLATFORMS=["sensor"]
CONF_UPDATE_INTERVAL="update_interval"
CONF_WEEKEND_ANALYSIS="enable_weekend_analysis"
CONF_CONFIDENCE_THRESHOLD="confidence_threshold"
DEFAULT_UPDATE_INTERVAL=3
DEFAULT_WEEKEND_ANALYSIS=True
DEFAULT_CONFIDENCE_THRESHOLD=50
UPDATE_INTERVAL=timedelta(hours=DEFAULT_UPDATE_INTERVAL)
MODEL_VERSION="technical-heuristic-v3"
PREDICTION_HORIZON="next_trading_session"
MAX_DATA_AGE_HOURS=30
MARKETS={
 "sp500":{"symbol":"SPY","name":"S&P 500 (SPY proxy)","prediction_unique_id":"market_prediction_s_p_500_prediction","cfd_unique_id":"market_cfd_signal_sp500","prediction_name":"S&P 500 Prediction","cfd_name":"S&P 500 CFD Signal","currency":"USD"},
 "ftse100":{"symbol":"EWU","name":"UK Large Cap (EWU proxy)","prediction_unique_id":"market_prediction_ftse_100_prediction","cfd_unique_id":"market_cfd_signal_ftse100","prediction_name":"FTSE 100 Prediction","cfd_name":"FTSE 100 CFD Signal","currency":"USD"},
 "gold":{"symbol":"GC=F","name":"Gold Futures","prediction_unique_id":"market_prediction_gold","cfd_unique_id":"market_cfd_signal_gold","prediction_name":"Gold Futures Prediction","cfd_name":"Gold CFD Signal","currency":"USD"},
 "silver":{"symbol":"SI=F","name":"Silver Futures","prediction_unique_id":"market_prediction_silver","cfd_unique_id":"market_cfd_signal_silver","prediction_name":"Silver Futures Prediction","cfd_name":"Silver CFD Signal","currency":"USD"},
 "oil":{"symbol":"CL=F","name":"Crude Oil WTI Futures","prediction_unique_id":"market_prediction_oil","cfd_unique_id":"market_cfd_signal_oil","prediction_name":"Crude Oil Prediction","cfd_name":"Oil CFD Signal","currency":"USD"},
}
