# Method and evaluation

The calculations below describe the 3.0.2 baseline retained in 3.1.0b1. [Overnight comparisons](OVERNIGHT.md) covers the development models, strength scale and paired scoring.

## Before the open

Each morning the system forecasts three comparisons separately. Direction uses a regularised linear regression on past signs (−1, 0, +1). A separate regression estimates percentage movement from the matching reference. The input series contains up to five years of unadjusted daily prices. Forecast fitting uses at most 450 completed observations after a 21-session warm-up and needs at least 90 training rows.

The predictors are the last one-, five- and twenty-session percentage changes and the previous opening gap. If the target index is still pre-market, the system also checks the Nikkei 225 and S&P/ASX 200. A same-date Asian close must be past its scheduled end and a short reporting delay. The quote timestamp must corroborate completion. Missing foreign markets are omitted. On historical foreign holidays, missing features are zero. Where the corresponding Asian close is missing for today's run the replay fits without that series.

Input changes and fitted return targets are clipped to ±4 percentage points to limit the influence of outliers. The ridge penalty is 70 on the percentage inputs and 1 on the intercept. Each feature at row i uses target-market prices strictly before row i. All learned coefficients use earlier rows. The sign of the fitted value is the directional call. Its absolute value multiplied by 500, capped at 100, gives strength. This is an adjustable score scale and has no calibrated probability interpretation.

## During trading

After the open, the current quote provides information unavailable to the morning forecast. The system scales historical open-to-close returns by remaining session time. Drift scales with time and residual variation scales with the square root of time. The resulting scenarios use the latest timestamped price and compare against the previous completed close and, when available, the current open. The intraday direction is the majority side. The estimated return uses the average scenario. A 55/45 split gives strength 50, and 60/40 reaches the cap of 100. This simple assumption can fail around news, volatile opens and closing auctions. It is not an intraday backtest.

The CFD label uses direction and the configured strength threshold. FLAT, a proxy or insufficient strength gives neutral. A closed market or untrusted quote produces a status. No brokerage connection is present.

## Historical replay

On an active pre-market prediction sensor, inspect `estimates → close_vs_previous_close → backtest → 250` or choose another comparison and window. The replay fits each forecast to rows preceding its actual outcome. It includes the following fields.

- `accuracy` and `scored` show directional accuracy and the number of non-flat outcomes.
- `always_up` scores the same rows as though every call had been UP.
- `legacy` applies the 3.0.0 formula to prior completed candles for the same instrument. It cannot reconstruct the original live ETF or intraday feed.
- `up_calls`, `down_calls`, `up_accuracy` and `down_accuracy` show how the model behaves in each direction.
- `coverage` reports the fraction of non-flat outcomes that received a directional call.

Windows require 30, 90 or 250 completed observations and at least 30 non-flat outcomes. Flat prices are excluded from both model and benchmark denominators. A FLAT call on a moving day counts as a miss. Data revisions, missing sessions, delayed publication, exchange calendars, futures rolls and the original training choices can bias estimates. Historical daily bars cannot reproduce exactly what was published at 07:45. Some FTSE feeds repeat the previous close as the opening value. Check the denominator before interpreting opening accuracy.

The model was developed with historical data. An observed advantage during development needs confirmation with future calls. No minimum success rate is promised.

## Recorded calls

A direct forecast stores a first, morning and latest snapshot for each session when available. The morning slot is the first successful weekday refresh in the interval 07:45–07:55 London time. Runs later in the day cannot fill a missed morning slot. History stores only symbols, sessions, model versions, timestamps, directions and reconciled outcomes. It excludes raw price series. The in-memory journal keeps at most 756 sessions per market. Persistent storage under Home Assistant's integration storage is opt-in. Disabling saving stops future writes. Removing the entry removes its stored journal.

After a close and a 30-minute grace period, a subsequent successful refresh can score forecasts against completed prices. The previous session and instrument must match. A missing or conflicting previous bar leaves the result pending. The actual close is the data provider's daily close, which can differ from an official settlement. The recorded morning and latest results have different information cutoffs. Compare them carefully.

`recorded_performance` contains counts and, given enough eligible observations, accuracy and the always-UP comparison. Disabled persistence, missing runs, flat outcomes, proxy calls and restarts can reduce the sample. A missing rate means there is insufficient evidence. Sensor timestamps describe the last refresh, not a streaming quote.
