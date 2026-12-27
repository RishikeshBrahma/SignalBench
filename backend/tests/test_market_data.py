"""Exercise the CSV boundary and domain rules using temporary files only."""

import csv

import pandas as pd
import pytest

from app.domain.data_loader import MarketDataError
from app.repositories.csv_market_data import CsvMarketDataRepository


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def rows():
    return [
        dict(date=date, ticker=symbol, open=100, high=105, low=95, close=102,
             adj_close=85, volume=0, is_benchmark=str(symbol == "^GSPC").lower())
        for date in ("2025-01-03", "2025-01-02")
        for symbol in ("AAPL", "JPM", "XOM", "^GSPC")
    ]


@pytest.fixture
def combined(tmp_path):
    return tmp_path / "processed" / "daily.csv"


def test_normalized_bars_without_raw_files(combined, rows, monkeypatch, tmp_path):
    rows[0]["volume"] = 5015000000
    write_csv(combined, rows)
    monkeypatch.chdir(tmp_path)
    bars = CsvMarketDataRepository(combined).load()
    assert list(bars) == list(rows[0])
    assert len(bars) == 8
    assert bars.date.is_monotonic_increasing
    assert pd.api.types.is_datetime64_any_dtype(bars.date)
    assert pd.api.types.is_numeric_dtype(bars.volume)
    assert bars.volume.max() == 5015000000
    assert bars.is_benchmark.dtype == bool
    assert set(bars.loc[bars.is_benchmark, "ticker"]) == {"^GSPC"}
    assert set(bars.loc[~bars.is_benchmark, "ticker"]) == {"AAPL", "JPM", "XOM"}
    assert bars.close.eq(102).all() and bars.adj_close.eq(85).all()


def test_missing_column(combined, rows):
    for row in rows:
        del row["volume"]
    write_csv(combined, rows)
    with pytest.raises(MarketDataError, match=r"daily.csv.*missing columns.*volume"):
        CsvMarketDataRepository(combined).load()


def test_duplicate_ticker_date(combined, rows):
    write_csv(combined, rows + [rows[1]])
    with pytest.raises(MarketDataError, match=r"daily.csv.*JPM.*2025-01-03.*duplicate"):
        CsvMarketDataRepository(combined).load()


@pytest.mark.parametrize("symbol", ["AAPL", "JPM", "XOM", "^GSPC"])
def test_required_symbols(combined, rows, symbol):
    write_csv(combined, [row for row in rows if row["ticker"] != symbol])
    with pytest.raises(MarketDataError, match="missing required symbols") as error:
        CsvMarketDataRepository(combined).load()
    assert symbol in str(error.value)


@pytest.mark.parametrize(("field", "value", "problem"), [
    ("date", "2025-02-30", "invalid date"),
    ("date", "", "invalid date"),
    ("ticker", "MSFT", "unexpected ticker"),
    ("ticker", "", "missing"),
    ("open", 0, "positive"),
    ("high", -1, "positive"),
    ("low", "inf", "finite"),
    ("close", "bad", "finite"),
    ("adj_close", "", "adj_close"),
    ("adj_close", -1, "positive"),
    ("high", 101, "OHLC"),
    ("low", 101, "OHLC"),
    ("open", 106, "OHLC"),
    ("close", 94, "OHLC"),
    ("close", "", "missing"),
    ("volume", -1, "nonnegative"),
    ("volume", "", "missing"),
    ("volume", "NaN", "finite"),
    ("is_benchmark", "true", "is_benchmark"),
    ("is_benchmark", "no", "true or false"),
    ("is_benchmark", "", "true or false"),
])
def test_invalid_row(combined, rows, field, value, problem):
    rows[0][field] = value
    write_csv(combined, rows)
    with pytest.raises(MarketDataError, match=problem) as error:
        CsvMarketDataRepository(combined).load()
    assert str(combined) in str(error.value)
    if field != "ticker":
        assert "AAPL" in str(error.value)


def test_benchmark_cannot_be_a_stock(combined, rows):
    rows[3]["is_benchmark"] = "false"
    write_csv(combined, rows)
    with pytest.raises(MarketDataError, match=r"\^GSPC.*is_benchmark"):
        CsvMarketDataRepository(combined).load()


def test_merge_actions_by_symbol_and_date_without_changing_bars(combined, rows, tmp_path):
    write_csv(combined, rows)
    raw = tmp_path / "custom_raw"
    write_csv(raw / "AAPL.csv", [
        {"Date": "2025-01-03", "Close": 999, "Dividends": 0.25, "Stock Splits": 0},
        {"Date": "2025-01-02", "Close": 999, "Dividends": 0, "Stock Splits": 2},
        {"Date": "2025-01-06", "Close": 999, "Dividends": 0, "Stock Splits": 0},
    ])
    write_csv(raw / "JPM.csv", [{"Date": "2025-01-03", "Dividends": 1.5}])
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.csv")}
    bars = CsvMarketDataRepository(combined, raw).load()
    assert len(bars) == len(rows)
    assert bars.close.eq(102).all() and bars.adj_close.eq(85).all()
    assert bars.loc[bars.ticker == "AAPL", "dividends"].tolist() == [0, 0.25]
    assert bars.loc[bars.ticker == "AAPL", "stock_splits"].tolist() == [2, 0]
    jpm = bars[bars.ticker == "JPM"]
    assert pd.isna(jpm.dividends.iloc[0]) and jpm.dividends.iloc[1] == 1.5
    assert jpm.stock_splits.isna().all()
    assert bars.loc[bars.ticker == "XOM", "dividends"].isna().all()
    assert all(path.read_bytes() == original for path, original in before.items())


@pytest.mark.parametrize(("date", "amount", "problem"), [
    ("2025-01-02", 1, "duplicate"),
    ("2025-01-03", "bad", "invalid dividends"),
    ("invalid", 1, "invalid date"),
])
def test_bad_raw_actions(combined, rows, tmp_path, date, amount, problem):
    write_csv(combined, rows)
    write_csv(tmp_path / "raw" / "XOM.csv", [
        {"Date": "2025-01-02", "Dividends": 0},
        {"Date": date, "Dividends": amount},
    ])
    with pytest.raises(MarketDataError, match=rf"XOM.csv.*XOM.*{problem}"):
        CsvMarketDataRepository(combined).load()
