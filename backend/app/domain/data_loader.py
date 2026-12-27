"""Normalize and validate daily bars and optional corporate actions in memory."""

from pathlib import Path

import pandas as pd

STOCKS = ("AAPL", "JPM", "XOM")
BENCHMARK = "^GSPC"
SYMBOLS = (*STOCKS, BENCHMARK)
PRICES = ("open", "high", "low", "close", "adj_close")
REQUIRED = ("date", "ticker", *PRICES, "volume", "is_benchmark")
ACTIONS = ("dividends", "stock_splits")


class MarketDataError(ValueError):
    """A source file cannot supply valid market data."""


def _reject(frame: pd.DataFrame, mask: pd.Series, source: Path, problem: str) -> None:
    if mask.any():
        i = mask.idxmax()
        row = frame.loc[i]
        raise MarketDataError(
            f"{source} row {i + 2} [{row['ticker'] or 'unknown symbol'} "
            f"{row['date']}]: {problem}"
        )


def _validate_keys(frame: pd.DataFrame, source: Path) -> None:
    dates = pd.to_datetime(frame["date"], format="%Y-%m-%d", errors="coerce")
    _reject(frame, dates.isna(), source, "missing or invalid date (expected YYYY-MM-DD)")
    frame["date"] = dates
    _reject(frame, frame.duplicated(["ticker", "date"]), source, "duplicate ticker/date")


def _numeric(frame: pd.DataFrame, column: str, source: Path) -> pd.Series:
    values = pd.to_numeric(frame[column], errors="coerce")
    invalid = values.isna() | values.isin([float("inf"), float("-inf")])
    _reject(frame, invalid, source, f"missing or invalid {column}, expected a finite number")
    return values


def validate_market_data(data: pd.DataFrame, source: Path) -> pd.DataFrame:
    """Validate a combined file, retaining the provider's separate price series."""
    missing = [name for name in REQUIRED if name not in data]
    if missing:
        raise MarketDataError(f"{source} [{', '.join(SYMBOLS)}]: missing columns {missing}")

    frame = data.loc[:, list(REQUIRED)].reset_index(drop=True)
    frame["ticker"] = frame["ticker"].astype("string").fillna("").str.strip().str.upper()
    _reject(frame, ~frame["ticker"].isin(SYMBOLS), source, "missing or unexpected ticker")
    absent = sorted(set(SYMBOLS) - set(frame["ticker"]))
    if absent:
        raise MarketDataError(f"{source}: missing required symbols {', '.join(absent)}")
    _validate_keys(frame, source)

    flags = frame["is_benchmark"].astype("string").str.strip().str.lower()
    _reject(frame, ~flags.isin(["true", "false"]), source, "is_benchmark must be true or false")
    frame["is_benchmark"] = flags.eq("true").astype(bool)
    _reject(
        frame, frame["is_benchmark"] != frame["ticker"].eq(BENCHMARK), source,
        f"is_benchmark must be true only for {BENCHMARK}",
    )

    for name in PRICES:
        frame[name] = _numeric(frame, name, source)
        _reject(frame, frame[name] <= 0, source, f"{name} must be positive")
    frame["volume"] = _numeric(frame, "volume", source)
    _reject(frame, frame["volume"] < 0, source, "volume must be nonnegative")

    for name in ("open", "close"):
        inside = frame[name].between(frame["low"], frame["high"])
        _reject(frame, ~inside, source, f"invalid OHLC: expected low <= {name} <= high")
    return frame.sort_values(["date", "ticker"], ignore_index=True)


def validate_actions(data: pd.DataFrame, ticker: str, source: Path) -> pd.DataFrame:
    """Take only action fields from one raw file. Its filename supplies the ticker."""
    if "date" not in data:
        raise MarketDataError(f"{source} [{ticker}]: missing column date")
    columns = [name for name in ACTIONS if name in data]
    frame = data.loc[:, ["date", *columns]].reset_index(drop=True)
    frame["ticker"] = ticker
    _validate_keys(frame, source)
    for name in columns:
        frame[name] = _numeric(frame, name, source)
    return frame
