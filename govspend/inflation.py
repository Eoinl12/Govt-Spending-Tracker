"""Inflation columns, one set per deflator series (materials, labour, cpi).

Assumption (also shown in the dashboard): the tracker states no price base, so costs
are treated as priced at the tracker's snapshot month (config.TRACKER_VERSIONS).

For each series s the projects table gets:
  inflation_factor_<s>             latest index / index at snapshot month. Multiply a
                                   cost by it to restate it in latest-month prices.
  price_change_since_start_pct_<s> index movement from the project's start month to
                                   the latest month (blank if not yet started).
Real costs are computed on demand as cost * factor, so any deflator can be used.
"""
from __future__ import annotations

import pandas as pd

from .config import TRACKER_VERSIONS

SERIES = ("materials", "labour", "cpi")


def lookup(index: pd.Series, dates: pd.Series) -> pd.Series:
    """Index level at the month of each date; NaN outside the series' range."""
    months = pd.to_datetime(dates).dt.to_period("M").dt.to_timestamp()
    return months.map(index)


def series_of(price_index: pd.DataFrame, name: str) -> pd.Series:
    return price_index[price_index["series"] == name].set_index("month")["index_2021_100"].sort_index()


def add_inflation_columns(projects: pd.DataFrame, price_index: pd.DataFrame) -> pd.DataFrame:
    df = projects.copy()
    df["price_base_month"] = df["dataset_id"].map(lambda d: pd.Timestamp(TRACKER_VERSIONS[d]["snapshot_month"]))
    for s in SERIES:
        idx = series_of(price_index, s)
        latest_month, latest = idx.index.max(), float(idx.iloc[-1])
        df[f"inflation_factor_{s}"] = latest / lookup(idx, df["price_base_month"])
        at_start = lookup(idx, df["start_date"]).where(df["start_date"] <= latest_month)
        df[f"price_change_since_start_pct_{s}"] = (latest / at_start - 1) * 100
    return df
