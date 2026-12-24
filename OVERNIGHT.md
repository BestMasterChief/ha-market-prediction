# Comparing the overnight forecasts

Version 3.1.0b1 keeps the 26 original sensor IDs. This development branch adds directional forecasts to evaluate alongside 3.0.2. It uses public Yahoo Finance symbols through the existing library. Review provider terms and delays before use.

## Choose how forecasts appear

| Mode | Headline and existing notifications | Additional inputs |
| --- | --- | --- |
| `baseline` | 3.0.2 calculation | None |
| `compare` (default) | 3.0.2 calculation | Side-by-side candidates |
| `enhanced` | Trial direction on the selected target when available, with a 3.0.2 fallback | Same candidates as compare |

The default target is still the close versus the previous close. Select the opening target if the question is where the market will open. The FTSE 08:05 forecast is a separate observation. Once markets open the existing intraday close calculation applies, with the morning comparison retained. The integration sends no notifications and places no orders.

**Extended sources** controls the larger set of Asian, currency, rates, energy and metal inputs at 07:45–07:55 Europe/London. Turn it off to keep only E-mini, volatility and the current commodity moves. In that configuration there is no new UK estimate. The existing proxy and history switches are independent.

## Which signal applies?

| Market and target | Inputs and limitations |
| --- | --- |
| S&P opening | Sign of the E-mini S&P move from the prior NYSE close to the sampled bar. The prior close follows holidays, early finishes and daylight-saving changes. A separate pre-open record can be made from 09:15 to just before 09:30 in New York. |
| S&P close | Morning regularised model using ES plus at least five other overnight features. Other pre-market runs, or insufficient secondary inputs, use the E-mini move. |
| FTSE close | A model trained on the opening gap of ISF.L, a UK tracker. This is an indirect estimate using Asian listings and exchange rates. It does not change the official FTSE opening forecast. |
| FTSE at 08:05 | Estimate of the index after its first five minutes relative to the prior close. EWU's late US move is included when available. The outcome needs the exact 08:00–08:05 London bar. No substitution with the daily open, an ETF or a later index price. |
| Gold close | Direction of the current gold futures price against its previous completed daily close. |
| Silver and WTI close | Morning sign regressions using each instrument’s current move and movements since London midnight. WTI also uses energy products and volatility. Both fall back to 3.0.2 if the required inputs are missing. With extended sources off they use the current move only. |
| Close versus open | Original model. A commodity already trading at breakfast receives no retrospective opening forecast. |

For UK inputs, the system checks F100.AX and RIO.AX against the Australian session and a confirming close timestamp. Australian listings are converted using AUDGBP=X and rebased using the median local opening ratio from the seven preceding UK dates, with at least three observations. HSBC, Standard Chartered and Prudential use 0005.HK, 2888.HK and 2378.HK converted to pence via HKDGBP=X and compared with the corresponding HSBA.L, STAN.L and PRU.L closes. The Hang Seng contributes its move since the Hong Kong open. At least two Asian features are required. The additional EWU feature uses the same prior date after the London close, adjusted for GBPUSD=X. Tracking errors, corporate actions, time differences and liquidity affect these estimates.

The US and commodity models share overlapping currency, Nasdaq, Treasury, copper, gold, silver, Brent and WTI histories. The WTI model can use RBOB petrol, heating oil and natural gas. The beta ships frozen sign models trained only on dates through 31 December 2025. Each uses up to 360 past rows, clips percentage features to ±4, standardises with a minimum scale of 0.08 and clips standardised features to ±4. A missing secondary feature contributes its training mean. The ridge penalties are 1 for the intercept and 70 for coefficients. Earlier sessions are ineligible for these fitted forecasts. [The offline fitting utility](tools/fit_signals.py) takes dated feature tables. No historical price files are bundled, and no training or automatic coefficient updates occur inside HA.

## Timing, contract rolls and failures

A bar timestamp marks its start. Optional intraday inputs require a completed five-minute bar ending at least 15 minutes before the refresh. Its start must be within the existing 35-minute limit. Historical anchors must match the requested instant. The primary provider can use a current timestamped quote or a completed five-minute bar. Optional UK outcome collection waits at least 15 minutes after 08:05.

Both E-mini prices come from a single tape. A dated March, June, September or December contract is preferred. The selector changes on Monday of the third-Friday week. When either date is the 7th through 22nd of a quarterly expiry month, the continuous ES=F backup is disabled. On other days that backup can still contain vendor adjustments. Inspect the recorded symbol. Missing, mismatched or unchanged futures references fall back to the baseline. No paid ICE or brokerage feed is required.

A full London run can request up to 33 supplemental series plus an outstanding UK outcome. Requests are shared across markets and limited to three concurrent jobs with a 35-second overall deadline. Individual optional failures leave other inputs usable. The comparison is skipped on a stale primary price, an inactive market or ETF fallback. ETF predictions never enter the direct journal. When the underlying provider is unavailable, the ordinary stale or error state applies.

## Strength and selection

A star in the examples marks a move passing a volatility filter. Divide the previous completed US volatility index close by √252 to get a daily scale in percentage points. Use one quarter of that scale for the S&P opening and one half for the closing calls. The symbols are ^VIX, ^GVZ, ^VXSLV and ^OVX. If a prior reading is missing, use the standard deviation of the last 20 completed returns. The S&P opening can finally use 0.25% when neither scale is available. A regression must agree with the price move for the filter to pass. Unselected calls are still evaluated.

A fitted score uses the same strength scale as 3.0.2. A direct move scores 50 at the filter threshold and is capped at 100. These are heuristic strengths. The actual historical hit rates live in separate attributes. Expected Return stays on the original independent magnitude model. In enhanced mode a disagreement with the original sign, a failed filter or weak trial strength suppresses the CFD label. A candidate cannot originate or reverse a CFD signal.

## Reviewing results

Open the prediction entity's attributes or use the optional [comparison card](examples/comparison.yaml) and [morning template](examples/comparison-message.jinja). Substitute the actual sensor IDs. The existing dashboard and message template remain valid.

- `comparison` reports this run's baseline, candidate, method, input details, filter and any fallback by target. The experimental target for London is `ftse_0805_vs_previous_close`.
- `morning_comparison` and `us_preopen_comparison` preserve the first direct call in each window. Both the start and completion timestamps must fit inside the window. Later refreshes cannot create a missed call.
- `comparison_performance` reports up to 250 moving outcomes per slot and target. It includes fallback counts and, after 30 scored calls, candidate, matched baseline, always-UP, UP-call and DOWN-call accuracy. The selected subset has its own count, coverage and rates. The 08:05 target has no 3.0.2 forecast.
- `last_0805_session`, `last_0805_actual` and `last_0805_result` are reconciled separately. A missing or delayed exact bar leaves the reading pending. Historical opening prices that repeat the previous close are excluded as actual ties.
- `baseline_estimate` holds the original estimate when the trial replaces a headline. Historical daily backtests remain attributed to the original model. Older journal records are not converted into trial results.

The journal is memory-only unless local history is enabled. Only compact forecasts, timing, source labels and outcomes are stored. Trial accuracy needs prospective observations. Results may differ substantially by forecast time and direction, especially on quiet days.
