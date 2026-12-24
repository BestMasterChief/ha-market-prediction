"""Deterministic OHLC data. No provider, credentials or market history needed."""

from datetime import date, timedelta
from math import sin

from custom_components.market_prediction.model import Bar
from custom_components.market_prediction.provider import Prices, Quote


def bars(last=date(2026, 12, 23), count=810):
    data = []
    for i in range(count):
        price = 100 + sin(i * 0.17) * 2 + i * 0.02
        start = price + sin(i * 0.4)
        day = last - timedelta(days=count - i - 1)
        data.append(Bar(day, start, price, price + 2, price - 2, 200 + i))
    return tuple(data)


def live_prices(period, now):
    prior = bars(period.previous.day)
    current = Bar(period.session.day, 115, 117, 119, 114)
    return Prices((*prior, current), Quote(117, now - timedelta(minutes=5), "quote"))
