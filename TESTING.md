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
```

The smoke test creates a temporary empty configuration, loads the component, supplies synthetic prices, registers 26 entities, applies options and checks reload and unload. The test uses the Home Assistant Python package directly. It does not open a Home Assistant web server or interact with an existing instance.

The unit tests use both winter and summer London times, the week of mismatched US and UK daylight saving, Christmas closures, half-days and Sunday evening futures sessions. They also check for leakage of future prices, stale quotes, delayed availability, missing history, sources, isolated errors, cancellation and persistence. Keep sensitive configuration, cached prices and generated files out of commits.
