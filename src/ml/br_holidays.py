"""Brazilian national holidays + Black Friday, for delivery-risk features.

Uses the `holidays` package (python-holidays) when it is installed; otherwise falls back to a built-in
calendar: the fixed national holidays plus the Easter-based ones (Carnival, Good Friday, Corpus Christi).
Carnival and Corpus Christi are optional days off in many states but slow logistics everywhere, so they count.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd

FIXED = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def black_friday(year: int) -> date:
    """Fourth Friday of November."""
    d = date(year, 11, 1)
    first_friday = d + timedelta(days=(4 - d.weekday()) % 7)
    return first_friday + timedelta(weeks=3)


@lru_cache(maxsize=None)
def holiday_dates(year: int) -> frozenset[date]:
    days = {date(year, m, d) for m, d in FIXED}
    e = easter(year)
    days |= {e - timedelta(days=48), e - timedelta(days=47), e - timedelta(days=2), e + timedelta(days=60)}
    try:  # python-holidays adds anything we missed (e.g. new national holidays)
        import holidays as pyholidays
        days |= set(pyholidays.Brazil(years=year).keys())
    except ImportError:
        pass
    return frozenset(days)


def _calendar(start_year: int, end_year: int) -> np.ndarray:
    days = sorted(d for y in range(start_year, end_year + 1) for d in holiday_dates(y))
    return np.array(days, dtype="datetime64[D]")


def add_holiday_features(orders: pd.DataFrame) -> pd.DataFrame:
    """holidays_in_window: national holidays between purchase and promised date
    days_to_next_holiday: days from purchase to the next holiday (capped at 60)
    black_friday_window: purchased from 3 days before to 10 days after Black Friday"""
    out = orders.copy()
    buy = out["purchase_ts"].dt.normalize().values.astype("datetime64[D]")
    due = out["estimated_delivery_date"].dt.normalize().values.astype("datetime64[D]")
    years = pd.DatetimeIndex(out["purchase_ts"]).year
    cal = _calendar(int(years.min()), int(years.max()) + 1)
    start = np.searchsorted(cal, buy, side="left")
    end = np.searchsorted(cal, due, side="right")
    out["holidays_in_window"] = np.clip(end - start, 0, None)
    nxt = cal[np.clip(start, 0, len(cal) - 1)]
    out["days_to_next_holiday"] = np.clip((nxt - buy).astype(int), 0, 60)
    bf = np.array([np.datetime64(black_friday(int(y))) for y in years], dtype="datetime64[D]")
    delta = (buy - bf).astype(int)
    out["black_friday_window"] = ((delta >= -3) & (delta <= 10)).astype(int)
    return out
