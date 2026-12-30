"""Coordinate independent market snapshots and a restart-safe optional journal."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from functools import partial
from time import perf_counter

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from . import feeds, outlook, signals
from .analysis import ASIA, Result, analyse, confirmed_context, context_ready, inactive
from .const import (
    BASELINE,
    CONF_HISTORY,
    CONF_INTERVAL,
    CONF_MODE,
    CONF_PROXY,
    CONF_SCHEDULE,
    CONF_TARGET,
    CONF_THRESHOLD,
    CONF_WEEKEND,
    DEFAULTS,
    DOMAIN,
    MARKETS,
    NAME,
    VERSION,
)
from .history import Journal
from .provider import StaleData, download
from .sessions import LIVE, PRE, WEEKEND, next_update, window

_LOGGER = logging.getLogger(__name__)
OPTIONAL_DEADLINE = 35


def _plan(now):
    periods = {key: window(market.calendar, now) for key, market in MARKETS.items()}
    contexts = {}
    for key in ("ftse100", "sp500"):
        period = periods[key]
        if period.status == PRE:
            for symbol, calendar in ASIA.items():
                if session := context_ready(calendar, period.session.day, now):
                    contexts[symbol] = session
    return periods, contexts


def _compare(outcomes, periods, now, inputs, options):
    """An optional feed or experiment may fail without losing the base snapshot."""
    for key, outcome in outcomes.items():
        try:
            calls = signals.candidates(key, periods, now, inputs, outcome, options)
            if calls:
                merged = outcome.data.copy()
                signals.attach(merged, calls, options)
                outcome.data = merged
        except Exception as exc:
            _LOGGER.debug("%s optional model unavailable (%s)", key, type(exc).__name__)
            outcome.data["comparison_error"] = "Using 3.0.2"


def history_store(hass, entry_id):
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.forecasts", atomic_writes=True)


class MarketPredictionCoordinator(DataUpdateCoordinator[dict]):
    """One atomic market update. Progress notifications keep the old values visible."""

    def __init__(self, hass, entry):
        self.processing = False
        self.progress = 0
        self.source = "Waiting"
        self._timer = None
        self._closed = False
        self._journal = Journal()
        self._saving = False
        self._store = history_store(hass, entry.entry_id)
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=NAME,
            manufacturer="BestMasterChief",
            model="Technical market outlook",
            sw_version=VERSION,
        )
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None
        )
        self.update_interval = timedelta(hours=self._options()[CONF_INTERVAL])

    def _options(self):
        entry = self.config_entry
        return {**DEFAULTS, **entry.data, **entry.options}

    async def async_apply_options(self, hass, entry):
        """HA listeners apply settings without a system restart or entry reload."""
        self.update_interval = timedelta(hours=self._options()[CONF_INTERVAL])
        await self.async_request_refresh()

    def _cancel_timer(self):
        if self._timer is not None:
            self._timer()
            self._timer = None

    async def async_shutdown(self):
        self._closed = True
        self._cancel_timer()
        await super().async_shutdown()

    async def _scheduled_refresh(self, _when):
        self._timer = None
        if not self._closed and not self.config_entry.pref_disable_polling:
            await self.async_request_refresh()

    async def _schedule(self, close=None, ready=False):
        self._cancel_timer()
        if not self._options()[CONF_SCHEDULE] or self.config_entry.pref_disable_polling:
            return
        now = datetime.now(UTC)
        when = await self.hass.async_add_executor_job(next_update, now)
        when = outlook.next_check(when, now, close, ready)
        if not self._closed:
            self._timer = async_track_point_in_utc_time(
                self.hass, self._scheduled_refresh, when
            )
            return when

    def _progress(self, completed, source):
        self.progress = round(100 * completed / len(MARKETS))
        self.source = source
        if self.data is not None:
            self.async_update_listeners()

    async def _download(self, symbol, session, now):
        for attempt in range(2):
            try:
                async with asyncio.timeout(30):
                    return await self.hass.async_add_executor_job(
                        download, symbol, session, now
                    )
            except TimeoutError:
                # The executor job may still be finishing. Do not start a duplicate.
                raise
            except Exception as exc:
                if attempt or type(exc).__name__ == "YFRateLimitError":
                    raise
                await asyncio.sleep(1)

    async def _extra_prices(self, requests, now):
        """Bound traffic and latency. No retries or background polling."""
        inputs = {}
        limit = asyncio.Semaphore(3)
        rate_limited = False

        async def one(key, request):
            nonlocal rate_limited
            async with limit:
                if rate_limited:
                    return
                try:
                    tape = await self.hass.async_add_executor_job(
                        feeds.fetch, request, now
                    )
                    if tape is not None:
                        inputs[key] = tape
                except Exception as exc:
                    if type(exc).__name__ == "YFRateLimitError":
                        rate_limited = True
                    _LOGGER.debug(
                        "%s optional price unavailable (%s)", key, type(exc).__name__
                    )

        try:
            async with asyncio.timeout(OPTIONAL_DEADLINE):
                await asyncio.gather(*(one(k, r) for k, r in requests.items()))
        except TimeoutError:
            _LOGGER.debug("Optional price deadline reached")
        return inputs

    async def _context(self, symbol, session, now):
        try:
            prices = await self._download(symbol, None, now)
            return confirmed_context(prices, session, now)
        except Exception as exc:
            _LOGGER.debug("%s context unavailable (%s)", symbol, type(exc).__name__)
            # Missing optional data cannot block the main instrument.
            return None

    async def _market(self, key, period, now, options, context_tasks):
        market = MARKETS[key]
        if period.status == WEEKEND and not options[CONF_WEEKEND]:
            return key, Result(inactive(key, period, WEEKEND))

        async def evaluate(symbol, proxy=False):
            prices = await self._download(
                symbol, period.session if period.status == LIVE else None, now
            )
            context = {}
            if period.status == PRE and market.proxy and not proxy:
                for name, task in context_tasks.items():
                    if (bars := await task) and bars[-1].day == period.session.day:
                        context[name] = bars
            return await self.hass.async_add_executor_job(
                partial(
                    analyse,
                    key,
                    period,
                    now,
                    prices,
                    context,
                    options[CONF_TARGET],
                    options[CONF_THRESHOLD],
                    proxy=proxy,
                )
            )

        try:
            return key, await evaluate(market.symbol)
        except Exception as error:
            if market.proxy and options[CONF_PROXY] and period.status == PRE:
                try:
                    return key, await evaluate(market.proxy, True)
                except Exception as fallback_error:
                    _LOGGER.debug(
                        "%s fallback unavailable (%s)",
                        key,
                        type(fallback_error).__name__,
                    )
            reason = type(error).__name__
            _LOGGER.debug("%s data unavailable (%s)", key, reason)
            message = "Stale data" if isinstance(error, StaleData) else "Data error"
            if not period.active:
                message = period.status
            return key, Result(inactive(key, period, message, reason))

    async def _persistence(self, enabled):
        if enabled == self._saving:
            return True
        if enabled:
            try:
                stored = await self._store.async_load()
                self._journal = Journal(stored)
            except Exception:
                _LOGGER.warning(
                    "Could not load forecast history, leaving stored data untouched"
                )
                return False
        self._saving = enabled
        return True

    async def _async_update_data(self):
        now = datetime.now(UTC)
        options = self._options()
        start = perf_counter()
        self.processing = True
        tasks = []
        result = {}
        warnings = []
        try:
            self._progress(0, "Starting")
            if not await self._persistence(options[CONF_HISTORY]):
                warnings.append("History load failed")
            periods, contexts = await self.hass.async_add_executor_job(_plan, now)
            background = {
                s: asyncio.create_task(self._context(s, p, now))
                for s, p in contexts.items()
            }
            tasks.extend(background.values())
            jobs = [
                asyncio.create_task(self._market(k, p, now, options, background))
                for k, p in periods.items()
            ]
            tasks.extend(jobs)
            requests = feeds.plan(
                periods, now, options, any(self._journal.pending_early(now))
            )
            extras = asyncio.create_task(self._extra_prices(requests, now))
            tasks.append(extras)
            outcomes = {}
            for count, future in enumerate(asyncio.as_completed(jobs), 1):
                key, outcome = await future
                outcomes[key] = outcome
                self._progress(count, MARKETS[key].name)
            inputs = await extras
            if options[CONF_MODE] != BASELINE:
                await self.hass.async_add_executor_job(
                    _compare, outcomes, periods, now, inputs, options
                )
                self._journal.reconcile_early(
                    outcomes["ftse100"], inputs.get("^FTSE"), now
                )
            close = outlook.uk_close(periods["ftse100"], now)
            try:
                noise, estimates = await self.hass.async_add_executor_job(
                    outlook.prepare, periods, outcomes, now, close
                )
            except Exception as exc:
                _LOGGER.debug("Price guide unavailable (%s)", type(exc).__name__)
                noise, estimates = {}, {}
            generated = datetime.now(UTC)
            previous = (self.data or {}).get("outlook", {})
            result["outlook"] = outlook.publish(previous, estimates, close, generated)
            result["london_close"] = close
            result["noise"] = noise
            for key, outcome in outcomes.items():
                data = outcome.data
                period = periods[key]
                if data.get("session") and (
                    (period.status == PRE and generated >= period.session.start)
                    or (period.status == LIVE and generated >= period.session.end)
                ):
                    outcome = Result(
                        inactive(key, period, "Stale data", "Session changed")
                    )
                    data = outcome.data
                data["generated_at"] = generated.isoformat()
                target = data.get("prediction_horizon", options[CONF_TARGET])
                self._journal.observe(key, outcome, now, target)
                if data["error"] or data.get("proxy"):
                    warnings.append(f"{key}: {data['error'] or 'proxy'}")
                result[key] = data
            if self._saving and self._journal.changed:
                try:
                    await self._store.async_save(self._journal.records)
                    self._journal.changed = False
                except Exception:
                    warnings.append("History save failed")
            ready = close and result["outlook"].get("for_close") == close.isoformat()
            boundary = await self._schedule(close, ready)
            if not self.config_entry.pref_disable_polling:
                poll = datetime.now(UTC) + self.update_interval
                result["next_check"] = min(boundary, poll) if boundary else poll
        finally:
            self.processing = False
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

        statuses = {result[k]["data_status"] for k in MARKETS}
        status = "Complete with warnings" if warnings else "Complete"
        if len(statuses) == 1 and "Current" not in statuses:
            status = statuses.pop()
        result.update(
            status=status,
            progress=100,
            current_source="Analysis complete",
            last_error="; ".join(warnings) or None,
            processing_time=round((perf_counter() - start) / 60, 3),
            last_updated=datetime.now(UTC),
        )
        return result
