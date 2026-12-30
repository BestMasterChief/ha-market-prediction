# Price guide and London close

[Forecast card](examples/forecast-card.yaml) · [Notification example](examples/market-alert.yaml) · [Install or upgrade](INSTALLATION.md)

## Read the price first

The default percentage compares the estimated session close with the previous trading close. The two dates can span a weekend or holiday. The selected headline determines the reference. A close-versus-open forecast needs the actual opening price. The card labels the basis for each market.

For example, +0.1551% from a previous close of 10,938.00 gives an estimated close of 10,954.96. A delayed quote of 10,950.25 leaves just 4.71 points to that estimate. A positive daily forecast can coexist with a quote already above the estimate. Check the **gap**, which is the estimated level minus the quote, and the quote timestamp. A zero gap can hide a difference below the displayed precision.

The indices use points. Gold and silver use US dollars per troy ounce and WTI uses US dollars per barrel. A broker's CFD can have a different spread, contract, session, currency and price.

## Apply the time and price limits together

- **Fresh** ends at the earliest of 15 minutes after the calculation, 30 minutes after the quote timestamp or the market close. The time rounds down to the minute. A forecast issued at 10:00 UK with a 09:44:58 quote expires at 10:14. A five-minute bar uses the time when the completed bar began.
- **Expired** removes the active level. The old price can remain visible for context. **Refresh market forecasts** requests a shared update across the five markets. Check the resulting times, since data may still be delayed.
- **Watch BUY below** means the price must also be above the reference. **Watch SELL above** means the price must also be below the reference. Both limits are exclusive. A valid watch can exist while the quote is outside its range.
- **Wait** can indicate a pre-market reading, a proxy, stale data, disagreement between the direction and the expected move, insufficient history or too little remaining price movement. A daily long or short label alone cannot establish an entry window.

The experimental price buffer starts with the median absolute open-to-close move over 60 completed sessions. It scales with the square root of the part of a session covered by the quote delay plus 15 minutes. The calculation reserves at least two price increments and rounds the level inward. The short window limits the age of a quote. No optimal trading time or profitable strategy has been established. Transaction costs and execution risk are outside this calculation. The integration places no orders.

## Find the sensors

Each market has a **Price Guide** and a **Review Window**. Under Settings → Devices & services, open the integration's device to confirm the entity IDs. For a default device name, the common prefix is `sensor.market_prediction_system_`.

| Market | Price guide suffix | Review window suffix |
| --- | --- | --- |
| FTSE 100 | `ftse_100_price_guide` | `ftse_100_review_window` |
| S&P 500 | `s_p_500_price_guide` | `s_p_500_review_window` |
| Gold | `gold_futures_price_guide` | `gold_futures_review_window` |
| WTI | `crude_oil_price_guide` | `crude_oil_review_window` |
| Silver | `silver_futures_price_guide` | `silver_futures_review_window` |

Read `basis`, `reference_price`, `estimated_price`, `quote`, `quote_at`, `generated_at`, `expires_at`, `remaining` and `unit` when available. An active watch includes `side`, `comparison`, `level`, `lower_bound`, `upper_bound` and `quote_in_band`. Check availability, `active` and the deadline before using a comparison. The last quote may no longer reflect the current price.

## Set up the optional card and phone example

1. In a dashboard's manual card editor, paste [forecast-card.yaml](examples/forecast-card.yaml) as one vertical stack. It uses built-in cards.
2. Compare your actual entity IDs with the examples before saving. They illustrate an upgraded registry with short prediction IDs such as `sensor.ftse_100_prediction`. A new registry may add the device prefix to those IDs. Check the refresh target, every forecast and signal row, the status sensor and the template prefixes.
3. For notifications, use [market-alert.yaml](examples/market-alert.yaml) as the YAML of a single automation. Adapt an existing morning alert if you have one. Replace `notify.mobile_app_your_phone` with your chosen phone action and update the sensor references, including those built from the market names in the templates. Keep your existing destination private.
4. The example assumes Home Assistant's time zone is **Europe/London**. Keep scheduled updates enabled and use the default close-versus-previous-close headline to compare the two forecasts. A manual run lacks the time trigger and is deliberately filtered out. Review the next normal trace.

### What happens each trading day

Five minutes before London closes, the integration requests a refresh for the FTSE 100, S&P 500 and gold outlook. If the FTSE estimate is missing it checks again two minutes before close. A separate regression uses up to 450 completed sessions. The last available price stands in for the unfinished close. That unfinished session supplies inputs only. Its result never enters the training labels or comparison journal.

The **London Close** timestamp sensor tracks the LSE schedule, including early closes, daylight saving and holidays. Its `markets` attribute holds one provisional set with `prepared_at` and `for_close`. A reload can restore that set for comparison. At the bell, the example labels each market's next session and the time of the provisional quote. US markets and futures may still be trading. **MIXED** means the estimated direction and the signed move disagree.

At **07:55 UK**, the example uses a fresh update generated since 07:45. It reports the previous close and updated estimate when the source and headline support it. It compares the prior direction only for matching trading dates. A missing evening outlook leaves the morning update available.

Both notifications require an eligible London session and a valid FTSE forecast. Missing or closed secondary markets are omitted. The integration itself does not send notifications or modify dashboards.
