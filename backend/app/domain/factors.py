"""Session-close factors for the normalized bars from CsvMarketDataRepository."""

from math import isfinite
from numbers import Real

import pandas as pd

from .data_loader import BENCHMARK, STOCKS

TREND_SESSIONS = 50
MOMENTUM_SESSIONS = 20
MARKET_SESSIONS = 200
VOLUME_SESSIONS = 20
ATR_SESSIONS = 14


def _wilder_atr(true_range: pd.Series) -> pd.Series:
    """Seed with the first 14 ranges' mean, then use (13 * prior ATR + TR) / 14."""
    # Start the exponential recurrence at the seed, leaving earlier dates empty.
    seeded = true_range.iloc[ATR_SESSIONS - 1:].copy()
    if not seeded.empty:
        seeded.iloc[0] = true_range.iloc[:ATR_SESSIONS].mean()
    return seeded.ewm(alpha=1 / ATR_SESSIONS, adjust=False).mean().reindex(true_range.index)


def _stock_factors(stock: pd.DataFrame, max_atr_pct: float | None) -> pd.DataFrame:
    """Compute trailing values on one stock's sorted sessions, including today unless shifted."""
    result = stock.copy()
    adjusted = stock["adj_close"]
    result["adj_close_sma_50"] = adjusted.rolling(TREND_SESSIONS).mean()
    result["adj_close_20_sessions_ago"] = adjusted.shift(MOMENTUM_SESSIONS)
    # Nullable comparisons keep an unavailable baseline distinct from a failed factor.
    result["trend_pass"] = adjusted > result["adj_close_sma_50"].astype("Float64")
    result["momentum_pass"] = adjusted > result["adj_close_20_sessions_ago"].astype("Float64")

    result["previous_adj_close"] = adjusted.shift(1)
    result["prior_volume_avg_20"] = stock["volume"].shift(1).rolling(VOLUME_SESSIONS).mean()
    price_rose = adjusted > result["previous_adj_close"]
    volume_above_average = stock["volume"] > result["prior_volume_avg_20"]
    # A flat or falling price must not turn an incomplete volume window into False.
    result["volume_pass"] = (price_rose & volume_above_average).astype("boolean").mask(
        result["prior_volume_avg_20"].isna()
    )

    # Use consistent unadjusted price units. On the first session only high-low exists.
    high, low = stock["high"], stock["low"]
    previous_close = stock["close"].shift(1)
    result["previous_close"] = previous_close
    result["true_range"] = pd.concat(
        [high - low, (high - previous_close).abs(), (low - previous_close).abs()], axis=1
    ).max(axis=1)
    result["atr_14"] = _wilder_atr(result["true_range"])
    result["atr_pct"] = 100 * result["atr_14"] / stock["close"]
    result["max_atr_pct"] = pd.Series(max_atr_pct, index=result.index, dtype="Float64")
    result["risk_pass"] = result["atr_pct"].astype("Float64") <= result["max_atr_pct"]
    return result


def calculate_factors(
    bars: pd.DataFrame, *, max_atr_pct: float | None = None
) -> pd.DataFrame:
    """Return stock bars with factor inputs and nullable pass flags, ordered by date and ticker.

    Trend and market direction compare adjusted close strictly above the current
    50- and 200-session simple averages respectively. Momentum compares with
    20 stock sessions ago. Volume requires both a rise in adjusted close and
    volume strictly above the prior 20-session mean. Only exact market dates match.

    ATR is in price units. Both atr_pct and max_atr_pct are in percentage points
    (e.g. 2 means 2%). Risk passes at or below the supplied maximum. Without a
    maximum, risk_pass is unavailable even when atr_pct can be computed.
    """
    if max_atr_pct is not None and (
        isinstance(max_atr_pct, bool)
        or not isinstance(max_atr_pct, Real)
        or not isfinite(max_atr_pct)
        or max_atr_pct < 0
    ):
        raise ValueError("max_atr_pct must be a finite, nonnegative percentage")

    ordered = bars.sort_values(["date", "ticker"], ignore_index=True)
    stocks = ordered.loc[ordered["ticker"].isin(STOCKS)]
    factors = pd.concat(
        [_stock_factors(stock, max_atr_pct) for _, stock in stocks.groupby("ticker", sort=False)]
    ).sort_index()

    market = ordered.loc[ordered["ticker"] == BENCHMARK, ["date", "adj_close"]].rename(
        columns={"adj_close": "benchmark_adj_close"}
    )
    market["benchmark_sma_200"] = market["benchmark_adj_close"].rolling(MARKET_SESSIONS).mean()
    market["market_direction_pass"] = (
        market["benchmark_adj_close"] > market["benchmark_sma_200"].astype("Float64")
    )
    return factors.merge(market, on="date", how="left", validate="many_to_one")
