# Tests

Use a clean virtual environment. The standard suite uses synthetic prices and simulated Home Assistant interfaces. No running server, credentials, downloads of market data or real configuration are needed during tests.

```shell
python -m pip install -r requirements-test.txt
python -m pytest -q
ruff check custom_components tests
ruff format --check custom_components tests
```

On Linux with Python 3.14.2 or later in the 3.14 series, install the exact Core version and run the standalone smoke test in a separate process.

```shell
python -m pip install -r requirements-test.txt homeassistant==2026.12.2
python tests/core_smoke.py
python tests/core_runtime.py
python tests/core_alert.py
python tests/core_dashboard.py
```

The smoke test creates a temporary empty configuration, loads the component, supplies synthetic prices, registers 37 entities, applies options and checks reload and unload. The test uses the Home Assistant Python package directly. It does not open a Home Assistant web server or interact with an existing instance.

The other three Core scripts exercise the complete closing and morning sequence with a fake clock, notification routing to a local collector, and the supplied dashboard with synthetic prices. The examples use a sample registry layout. Run each script in its own process. The tests use local data and never notify a phone.

The unit tests use both winter and summer London times, the week of mismatched US and UK daylight saving, Christmas closures, half-days and Sunday evening futures sessions. They also check for leakage of future prices, stale quotes, delayed availability, missing history, sources, isolated errors, cancellation and persistence. Keep sensitive configuration, cached prices and generated files out of commits.

## Development checks

The optional input boundary is replaced by deterministic test data. The suite verifies early US closes, expiry changes, ambiguous timestamps, fallback rules, holiday gaps, mode isolation, source timeouts and cancellation, paired history, the separate UK reading and the two notification templates. The Core smoke test runs a dated E-mini fixture, validates its volatility filter, changes mode and checks that the comparison survives a reload.

The offline fitter accepts five CSVs named `uk`, `uk_early`, `sp`, `silver` and `oil` with the .csv extension. Provide a unique ascending date column, an outcome column in percentage points and the feature columns named in [coefficients.py](custom_components/market_prediction/coefficients.py). The outcome is the ISF.L opening gap for the UK fits and close versus previous close for other fits. Use only past training dates. For example, run `python tools/fit_signals.py path/to/features --through 2025-12-31` to print coefficients for review. The script never writes into HA.
