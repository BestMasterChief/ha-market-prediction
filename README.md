# Market Prediction System v3.0.1

## ⚠️ IMPORTANT FINANCIAL DISCLAIMER ⚠️

**THIS INTEGRATION IS FOR EDUCATIONAL AND INFORMATIONAL PURPOSES ONLY. IT IS NOT FINANCIAL, INVESTMENT, OR TRADING ADVICE.** Predictions are heuristic estimates and may be wrong. No trading is performed.

## Features

- Preserves existing prediction, CFD-signal, progress, status, source, and processing-time entity IDs.
- Uses Yahoo Finance data through `yfinance`.
- Covers SPY, EWU, gold futures, silver futures, and WTI crude futures.
- Calculates transparent technical indicators and provides expected-return/confidence sensors.
- Includes retry handling, per-market failure isolation, timestamps, data granularity, and stale-data metadata.
- Runs during weekends using the latest available completed market data, so weekend testing does not produce an artificial `unavailable` state.

## Weekend behaviour

Weekend analysis is always enabled. Closed markets use the latest available data. The integration exposes `price_timestamp`, `data_granularity`, and `stale` attributes so the age of the data is visible.

## Installation

### HACS

1. Add `https://github.com/BestMasterChief/ha-market-prediction` as a custom repository with category **Integration**.
2. Download the integration.
3. Restart Home Assistant.
4. Add **Market Prediction System** from Settings → Devices & services.

The component directory is:

```text
custom_components/ha_market_predictor/
```

### Manual

Copy `custom_components/ha_market_predictor` into `/config/custom_components/`, restart Home Assistant, and add the integration through the UI.

## Existing entities preserved

`sensor.s_p_500_prediction`, `sensor.ftse_100_prediction`, `sensor.gold_futures_prediction`, `sensor.silver_futures_prediction`, `sensor.crude_oil_prediction`, the five CFD signal sensors, and the processing/progress/status/source/processing-time sensors retain their existing unique IDs.

## Configuration options

- Update interval: 1–24 hours.
- Minimum confidence for long/short signal: 10–95%.

There is no weekend enable/disable option in v3.0.1.

## Limitations

SPY and EWU are ETF proxies, not the underlying indices. GC=F, SI=F, and CL=F are futures contracts. Confidence is a heuristic model-strength score, not a calibrated probability. This integration is informational only and does not place trades.

## v3.0.1 changes

- Removed the weekend-disable path that caused sensors to appear unavailable during testing.
- Weekend refreshes now use the latest available market data.
- Added stale-data and source-timestamp metadata.
- Preserved existing dashboard-compatible entity IDs.
- Updated the HACS component path to `ha_market_predictor`.
