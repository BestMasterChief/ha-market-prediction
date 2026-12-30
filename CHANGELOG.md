# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.1.0b2] - 2026-12-30

- Pin yfinance 1.7.0 in the manifest and test requirements to resolve the Core 2026.12.2 dependency conflict.
- Add a price guide and an expiring review window for each of the five markets. Keep all 26 previous unique IDs.
- Prepare a provisional outlook five minutes before the London close. A timestamp sensor follows the exchange calendar, including half-days. Keep the outlook separate from the comparison journal.
- Supply a [dashboard](examples/forecast-card.yaml) with a refresh button and an optional [two-slot notification example](examples/market-alert.yaml). Show unsigned zero for gaps that round to zero.
- Test the new time boundaries, conditional prices, stale quotes, reloads and holiday behaviour in isolation.

## [3.1.0b1] - 2026-12-24

- Add baseline, side-by-side comparison and optional enhanced headlines without changing the 26 original registry IDs.
- Compare dated E-mini S&P futures, volatility filters, UK cross-listings and overnight commodity signals with 3.0.2.
- Keep the 07:45 London, FTSE 08:05 outcome and 09:15 New York comparisons separate. Record matched baseline, directional and selected-call accuracy.
- Reject incomplete fallback candles, limit supplemental requests and fall back when a reference cannot be verified.
- Include an optional comparison dashboard and message field. See [the development guide](OVERNIGHT.md).

## [3.0.2] - Unreleased

### Compatibility

- Restore the market_prediction directory and domain, original 26 unique IDs, options listener and weekend setting.
- The 3.0.1 domain ha_market_predictor requires separate migration planning. See INSTALLATION.md.
- Prediction text now gives direction or market/data status. Percentages use the separate Expected Return sensors.

### Forecasts and validation

- Prefer direct UK and US indices with explicit pre-market ETF fallback. Validate quote times against exchange sessions.
- Add separate opening, daily and intraday targets, a 07:45 London refresh, a bounded optional forecast journal, and walk-forward benchmark comparisons.
- Publish progress, apply settings without reloading the entry and isolate failures by market.
- Add deterministic tests, a Core smoke test and example templates.

## [2.2.3] - 2025-06-20

### Fixed
- ✅ **Home Assistant 2025 Compatibility**: Fixed "sensor no longer has a state class" error by adding proper `state_class` definitions to all sensors
- ✅ **GitHub Validation Issues**: 
  - Fixed HACS validation by removing invalid `domains` and `iot_class` keys from hacs.json
  - Fixed flake8 validation with proper Python code formatting, line length compliance, and removal of unused imports
- ✅ **Sensor State Classes**: Added proper `state_class="measurement"` to progress and processing time sensors
- ✅ **Code Quality**: All Python files now meet PEP8 standards with proper formatting

### Added
- ✅ **Options Flow**: Users can now reconfigure integration settings after initial setup
  - Change update intervals (1-24 hours)
  - Modify prediction times
  - Enable/disable weekend analysis
  - Adjust confidence thresholds (10-95%)
  - Set maximum prediction change limits (1-10%)
- ✅ **Reconfiguration Support**: API keys and basic settings can be changed via the "Configure" button
- ✅ **Enhanced Error Handling**: Better API validation and user-friendly error messages
- ✅ **Configuration Options**: More granular control over analysis parameters

### Improved
- ✅ **Integration Structure**: Better organization of code with proper flake8 compliance
- ✅ **API Validation**: Real-time validation of API keys during setup and reconfiguration
- ✅ **Documentation**: Updated README with comprehensive setup and troubleshooting guides
- ✅ **GitHub Actions**: Fixed validation workflows to properly test integration quality

## [2.2.2] - 2025-06-18

### Added
- Enhanced multi-source sentiment analysis with 10 financial news sources
- Real-time progress tracking showing current source being analyzed
- Processing time estimates and ETA calculations
- Current source sensor showing which news outlet is being processed

### Improved
- Sentiment analysis now takes 5-10 minutes with visible progress updates
- Weighted source reliability (Bloomberg, Reuters weighted higher)
- Better error recovery and API rate limiting

## [2.2.1] - 2025-06-16

### Fixed
- Home Assistant 2025 syntax compatibility updates
- Automation trigger syntax updated from `platform:` to `trigger:`
- Service calls updated from `service:` to `action:`

### Added
- Python script compatibility with pyscript integration
- Enhanced logging and error reporting

## [2.2.0] - 2025-06-14

### Added
- Multi-source sentiment analysis implementation
- Renaissance Technologies-inspired quantitative algorithm
- Technical analysis with RSI, momentum, moving averages
- Comprehensive prediction confidence scoring

### Features
- S&P 500 and FTSE 100 market direction predictions
- 6 sensor entities with detailed attributes
- Dashboard integration with pre-built cards
- Automation support for market alerts

## [2.1.0] - 2025-06-12

### Added
- Initial integration framework
- Alpha Vantage API integration
- Basic technical analysis implementation
- Home Assistant config flow support

## [2.0.0] - 2025-06-10

### Added
- Complete rewrite as Home Assistant custom integration
- HACS compatibility
- UI-based configuration
- Renaissance Technologies approach implementation
