"""Offline checks using synthetic daily bars and hand-calculated expectations."""

import pandas as pd
import pytest

from app.domain.factors import calculate_factors
from app.repositories.csv_market_data import CsvMarketDataRepository


def bars(ticker, sessions, *, close=100.0, volume=100):
    return pd.DataFrame({
        "date": pd.bdate_range("2024-01-02", periods=sessions),
        "ticker": ticker,
        "open": close,
        "high": close + 1,
        "low": close - 1,
        "close": close,
        "adj_close": close,
        "volume": volume,
        "is_benchmark": ticker == "^GSPC",
    })


def test_loader_input_sorted_by_session_and_kept_unchanged(tmp_path):
    aapl = bars("AAPL", 51)
    aapl["adj_close"] = range(1, 52)
    jpm = bars("JPM", 51, close=250.0, volume=500)
    jpm["adj_close"] = range(200, 149, -1)
    xom = bars("XOM", 51, close=70.0, volume=300)
    path = tmp_path / "combined.csv"
    pd.concat([aapl, jpm, xom, bars("^GSPC", 51)]).to_csv(path, index=False)
    data = CsvMarketDataRepository(path).load().sample(frac=1, random_state=42)
    before = data.copy(deep=True)

    result = calculate_factors(data, max_atr_pct=2)
    pd.testing.assert_frame_equal(data, before)
    expected = before.loc[~before.is_benchmark].sort_values(["date", "ticker"], ignore_index=True)
    pd.testing.assert_frame_equal(result[before.columns], expected)

    # The last 50 adjusted values are 2..51, 199..150 and 70 throughout.
    last = result.groupby("ticker").tail(1).set_index("ticker")
    assert list(last.index) == ["AAPL", "JPM", "XOM"]
    assert last.adj_close_sma_50.tolist() == [26.5, 174.5, 70]
    assert last.adj_close_20_sessions_ago.tolist() == [31, 170, 70]
    assert last.trend_pass.tolist() == [True, False, False]
    assert last.momentum_pass.tolist() == [True, False, False]
    assert last.prior_volume_avg_20.tolist() == [100, 500, 300]
    assert last.atr_14.tolist() == pytest.approx([2, 2, 2])
    assert last.risk_pass.tolist() == [True, True, False]


def test_warmups_have_nullable_flags_and_no_backfilled_values():
    data = pd.concat([bars("AAPL", 200), bars("^GSPC", 200)])
    result = calculate_factors(data, max_atr_pct=1)
    # Flat prices make all four strict comparisons fail once enough data exists.
    for value, flag, unavailable in [
        ("adj_close_sma_50", "trend_pass", 49),
        ("adj_close_20_sessions_ago", "momentum_pass", 20),
        ("prior_volume_avg_20", "volume_pass", 20),
        ("benchmark_sma_200", "market_direction_pass", 199),
        ("atr_pct", "risk_pass", 13),
    ]:
        assert result[flag].dtype == "boolean"
        assert result[value].iloc[:unavailable].isna().all()
        assert result[flag].iloc[:unavailable].isna().all()
        assert result[value].iloc[unavailable:].notna().all()
        assert result[flag].iloc[unavailable:].notna().all()
        assert not result[flag].iloc[unavailable:].any()


def test_exact_benchmark_dates_with_different_stock_histories():
    market = bars("^GSPC", 203, close=200.0).drop(index=200)
    market.loc[199, "adj_close"] = 300
    market.loc[201, "adj_close"] = 100
    # Only four overlapping stock sessions. Market history must precede the join.
    stock = bars("AAPL", 203).tail(4)
    other = bars("XOM", 203).tail(2)
    result = calculate_factors(pd.concat([stock, other, market]).iloc[::-1])
    assert len(result) == 6
    assert set(result.ticker) == {"AAPL", "XOM"}
    aapl = result.loc[result.ticker == "AAPL"].reset_index(drop=True)
    assert aapl.loc[0, "benchmark_adj_close"] == 300
    assert aapl.loc[0, "benchmark_sma_200"] == 200.5
    assert aapl.loc[0, "market_direction_pass"]
    assert aapl.loc[1, ["benchmark_adj_close", "benchmark_sma_200", "market_direction_pass"]].isna().all()
    for ticker in ("AAPL", "XOM"):
        tail = result.loc[result.ticker == ticker].tail(2)
        assert tail.benchmark_adj_close.tolist() == [100, 200]
        assert tail.benchmark_sma_200.tolist() == [200, 200]
        assert tail.market_direction_pass.tolist() == [False, False]


@pytest.mark.parametrize(("price", "volume", "expected"), [
    (101, 121, True),
    (101, 120, False),
    (101, 115, False),
    (100, 121, False),
    (99, 121, False),
])
def test_volume_requires_price_rise_and_strictly_above_prior_average(price, volume, expected):
    stock = bars("AAPL", 22)
    stock.loc[0, "volume"] = 500
    stock.loc[20, ["adj_close", "volume"]] = [price, volume]
    result = calculate_factors(stock)
    assert result.loc[20, "previous_adj_close"] == 100
    assert result.loc[20, "prior_volume_avg_20"] == 120  # (500 + 19 * 100) / 20
    assert bool(result.loc[20, "volume_pass"]) is expected
    assert result.loc[21, "prior_volume_avg_20"] == (1900 + volume) / 20


def test_atr_uses_raw_price_gaps_wilder_smoothing_and_percentage_points():
    stock = bars("JPM", 15, close=200.0)
    stock["adj_close"] = 50.0
    stock.loc[1, ["open", "high", "low", "close"]] = [220, 221, 219, 220]
    result = calculate_factors(stock)
    assert pd.isna(result.loc[0, "previous_close"])
    assert result.true_range.iloc[:3].tolist() == [2, 21, 21]
    assert result.atr_14.iloc[:13].isna().all()
    seed = (12 * 2 + 2 * 21) / 14
    assert result.loc[13, "atr_14"] == pytest.approx(seed)
    assert result.loc[14, "atr_14"] == pytest.approx((13 * seed + 2) / 14)
    assert result.loc[13, "atr_pct"] == pytest.approx(100 * seed / 200)
    assert result.max_atr_pct.isna().all()
    assert result.risk_pass.isna().all()


@pytest.mark.parametrize(("limit", "expected"), [(1.99, False), (2, True), (2.01, True)])
def test_risk_maximum_is_inclusive(limit, expected):
    result = calculate_factors(bars("XOM", 14), max_atr_pct=limit)
    assert result.loc[13, "atr_pct"] == pytest.approx(2)
    assert result.loc[13, "max_atr_pct"] == limit
    assert bool(result.loc[13, "risk_pass"]) is expected


@pytest.mark.parametrize("limit", [-1, float("nan"), float("inf"), True, "2"])
def test_invalid_risk_limits(limit):
    with pytest.raises(ValueError, match="max_atr_pct"):
        calculate_factors(bars("AAPL", 14), max_atr_pct=limit)


def test_future_bars_cannot_change_earlier_factors():
    history = pd.concat([bars("AAPL", 200), bars("^GSPC", 200)])
    future = pd.concat([bars("AAPL", 201, close=500.0, volume=800).tail(1),
                        bars("^GSPC", 201, close=50.0).tail(1)])
    earlier = calculate_factors(history, max_atr_pct=2)
    extended = calculate_factors(pd.concat([future, history]), max_atr_pct=2)
    pd.testing.assert_frame_equal(earlier, extended.iloc[:-1])
