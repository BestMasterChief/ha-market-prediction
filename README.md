# Market Prediction System 3.1.0b2

**Development branch.** The default comparison mode keeps the 3.0.2 headline and records new forecasts alongside it. The [overnight model guide](OVERNIGHT.md) explains the new inputs, timing, fallbacks and separate 08:05 London result. [Comparison card](examples/comparison.yaml) · [Comparison message](examples/comparison-message.jinja)

A Home Assistant custom integration for same-session forecasts and a provisional next-session outlook. It covers the FTSE 100, S&P 500, gold, silver and WTI crude. **Informational use only.** Forecasts can be wrong. The integration never places a trade. Review the terms for Yahoo Finance data before using it.

## New in beta 2

The integration keeps the original 26 sensor IDs and adds ten market sensors and a London close timestamp. Each market gets a price guide and a time window. They show the basis of the forecast, the estimated level, the most recent quote and the time remaining to review it. The London close sensor carries a provisional next-session outlook for the FTSE, S&P and gold.

This build pins `yfinance==1.7.0` for compatibility with Home Assistant Core 2026.12.2 and its `cffi==2.0.0`. Choose **3.1.0b2** with prereleases enabled. Existing `market_prediction` users can keep the configured entry. Check the [upgrade instructions](INSTALLATION.md) if your entry is under `ha_market_predictor`.

[Reading the price guide](PRICE_GUIDE.md) · [Forecast card](examples/forecast-card.yaml) · [Optional closing and morning notification](examples/market-alert.yaml)

## What will I see at 07:55?

The prediction sensor shows **UP**, **DOWN** or **FLAT**. By default the question is whether the session will close above or below the previous trading close. Change the headline comparison in the integration options. Before the open, the prediction entity also exposes all three comparisons in `estimates`.

| Comparison | Event | Reference |
| --- | --- | --- |
| `open_vs_previous_close` | Opening price | Previous close |
| `close_vs_previous_close` | Closing price | Previous close |
| `close_vs_open` | Closing price | Opening price |

Once trading starts, the opening direction becomes an observed result and the opening headline switches to close versus previous close. During the session, the two close estimates use the current price and time remaining. These estimates answer a question about the final level, not the return obtainable from the current price.

A scheduled refresh runs at 07:45 London time on weekdays. The integration sends no messages. A [message template](examples/morning-message.jinja) checks freshness in an existing 07:55 UK automation. An optional [dashboard card](examples/dashboard.yaml) shows morning and current forecasts, signal strength and recorded results. Adapt entity IDs to your registry.

## Sources and calendars

| Market | Preferred price | Calendar | Optional fallback |
| --- | --- | --- | --- |
| FTSE 100 | `^FTSE` | London Stock Exchange | EWU |
| S&P 500 | `^GSPC` | NYSE | SPY |
| Gold | `GC=F` | CME Globex Gold | None |
| Silver | `SI=F` | CME Globex Silver | None |
| Crude oil | `CL=F` | CME Globex Crude | None |

The ETF fallback is a labelled forecast for the proxy, with its own prices and history. It is only considered before the target market opens. A proxy call cannot create a long/short signal or enter the direct market journal. EWU trades in the US and can differ considerably from the FTSE 100. Futures may roll and have a different settlement time from the session close.

Pre-market analysis requires the last completed exchange session. Friday's close can be valid on Monday. During trading a source timestamp must belong to the current session, be at most 35 minutes old when sampled and never be in the future. A five-minute bar can stand in for a missing quote. A daily date label alone cannot establish live freshness.

**Weekend**, **Market holiday**, **Market closed**, **Stale data** and **Data error** replace the current directional text when appropriate. Numeric values clear to unknown. Check the status sensor's `last_error` and the last successful forecast attributes for context. Sessions use local exchange rules including daylight saving, shortened days and Sunday futures reopening. Calendar and provider corrections can arrive late.

## Install or upgrade

Read [INSTALLATION.md](INSTALLATION.md) first, especially if upgrading from 3.0.1. This tree restores the original `custom_components/market_prediction/` path and the 26 original unique IDs. It is intended for existing `market_prediction` entries and new setups.

## Settings

Under **Settings → Devices & services → Market Prediction System → Configure**, change any of the following. The running entry receives the new options and requests a refresh.

| Option | Default | Effect |
| --- | --- | --- |
| Forecast mode | Compare | Choose baseline, compare or enhanced |
| Extended sources | On | Add overseas markets, currencies, rates and commodities during the London morning window |
| Headline | Close vs previous close | Select the primary result |
| Interval | 3 hours | Regular refresh every 1–24 hours |
| Minimum strength | 50 | Threshold from 0 to 100 for the informational CFD label |
| Scheduled updates | On | Extra UK times and exchange transitions |
| Weekend analysis | On | Allow history refreshes during weekend closures. Open futures still update |
| Proxy fallback | On | Permit a clearly labelled ETF forecast before the open |
| Save history | Off | Opt into local history across restarts |

The extra weekday assessments are at 06:00, 07:45, 10:00, 12:00 and 15:00 Europe/London. Other refreshes handle exchange date changes, the US pre-open, market openings, closes and a final-price grace period. The last refresh resets the regular interval. Disabling scheduled updates leaves interval polling. Disabling automatic polling in Home Assistant takes precedence. Times are targets, and connectivity or startup delays can prevent a fresh result.

## Interpreting forecasts

- **Direction** is the sign of the directional model. FLAT denotes a tie. Before the open the baseline uses only completed target sessions, plus available completed Japanese and Australian sessions for the equity indices.
- **Confidence** keeps the historical sensor ID. It displays signal strength from 0 to 100. A score of 60 does **not** imply a 60% chance of success. Changing the threshold affects the CFD label only.
- **Expected Return** is an independently estimated percentage change from the selected reference. The more frequent sign and the average return can disagree. Old automation templates that parsed percentages from the prediction text should read the separate numeric entity.
- **Accuracy** is a count of correct directions divided by eligible outcomes. An improvement over always predicting UP needs evidence. Check the sample size, counts for both directions and comparison periods. Missing history stays absent.

See [Method and evaluation](METHOD.md) for the calculation, its limitations and the difference between historical replay and recorded calls.

## Privacy and testing

Market symbols are requested through yfinance. Extended comparisons can add up to 33 requests during the 07:45 window, plus a pending UK outcome. Select baseline mode to skip the extra feeds. No Home Assistant entity data, notification destinations or history are included in those requests. Saving the optional journal keeps up to 756 observed sessions per market on this Home Assistant instance. Without it, observations are held in memory until reload or restart. Normal HA Recorder policies still apply to entity states and attributes.

[Testing instructions](TESTING.md) cover deterministic unit tests and an isolated Core smoke test. [Changelog](CHANGELOG.md) lists version changes.
