"""Offline simulation checks using small synthetic sessions and factor rows."""

from unittest.mock import patch

import pandas as pd
import pytest

from app.domain.backtest import BacktestConfig, run_backtest


def fixture_bars(days=10, prices=None, opens=None, lows=None):
    dates = pd.bdate_range("2025-01-02", periods=days)
    base = {"AAPL": 100.0, "JPM": 50.0, "XOM": 25.0, "^GSPC": 500.0}
    prices = prices or {}
    opens = opens or {}
    lows = lows or {}
    rows = []
    for i, date in enumerate(dates):
        for ticker, default in base.items():
            close = prices.get((i, ticker), default)
            opening = opens.get((i, ticker), close)
            low = lows.get((i, ticker), min(opening, close) - 0.05)
            rows.append({
                "date": date, "ticker": ticker, "open": opening,
                "high": max(opening, close) + 0.05, "low": low, "close": close,
                "adj_close": close, "volume": 100,
                "is_benchmark": ticker == "^GSPC", "atr_14": 1.0,
                "dividends": 0.0, "stock_splits": 0.0,
            })
    return pd.DataFrame(rows)


def prepared_factors(bars, buys=(0,), score_zero=(), risk_missing=(),
                     buy_tickers=("AAPL",)):
    factors = bars.copy()
    factors["trend_pass"] = True
    factors["momentum_pass"] = True
    factors["market_direction_pass"] = True
    factors["volume_pass"] = True
    factors["risk_pass"] = True
    for column in ["trend_pass", "momentum_pass", "market_direction_pass",
                   "volume_pass", "risk_pass"]:
        factors[column] = factors[column].astype("boolean")
    for index in score_zero:
        factors.loc[
            (factors.date == sorted(factors.date.unique())[index])
            & factors.ticker.isin(["AAPL", "JPM", "XOM"]),
            ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"],
        ] = False
    # Default: only AAPL signals on session zero. Tests may request more candidates.
    for index in range(len(factors)):
        session = factors.iloc[index]["date"]
        session_num = list(sorted(factors.date.unique())).index(session)
        ticker = factors.iloc[index]["ticker"]
        if (ticker not in buy_tickers or session_num not in buys) and session_num not in score_zero:
            factors.loc[index, ["trend_pass", "momentum_pass", "market_direction_pass",
                                "volume_pass"]] = False
    for index in risk_missing:
        factors.loc[
            (factors.date == sorted(factors.date.unique())[index])
            & factors.ticker.eq("AAPL"), "risk_pass"
        ] = pd.NA
    return factors


def config(**overrides):
    values = dict(
        starting_equity=10_000,
        fee_pct=0,
        slippage_pct=0,
        monthly_profit_target_pct=50,
        max_overall_drawdown_pct=50,
        max_atr_pct=10,
    )
    values.update(overrides)
    return BacktestConfig(**values)


def run_with(bars, factors, settings=None):
    with patch("app.domain.backtest.calculate_factors", return_value=factors):
        return run_backtest(bars, settings or config())


def test_entry_signal_executes_at_next_open_and_benchmark_never_trades():
    bars = fixture_bars(opens={(1, "AAPL"): 110})
    factors = prepared_factors(bars)
    result = run_with(bars, factors)
    trades = result.development.trade_ledger
    entry = trades.loc[trades.ticker == "AAPL"].iloc[0]
    assert entry.signal_date == bars.date.iloc[0]
    assert entry.entry_date == sorted(bars.date.unique())[1]
    assert entry.entry_price == 110
    assert entry.entry_date != entry.signal_date
    assert "^GSPC" not in set(trades.ticker)


def test_simultaneous_buy_candidates_get_equal_cash_slices_before_sizing():
    bars = fixture_bars()
    factors = prepared_factors(bars, buys=(0,), buy_tickers=("AAPL", "JPM", "XOM"))
    dates = sorted(factors.date.unique())
    # Make all three valid buys on the same signal session.
    factors.loc[(factors.date == dates[0]) & factors.ticker.isin(["AAPL", "JPM", "XOM"]),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass",
                 "risk_pass"]] = True
    result = run_with(bars, factors, config(starting_equity=1_000))
    entries = result.development.trade_ledger
    entries = entries.loc[entries.entry_date == dates[1]]
    assert set(entries.ticker) == {"AAPL", "JPM", "XOM"}
    assert entries.set_index("ticker").shares.to_dict() == {"AAPL": 3, "JPM": 5, "XOM": 5}
    assert sum(entries.shares * entries.entry_price) <= 1_000
    assert max(entries.shares * 2) <= 10


def test_fees_and_slippage_reduce_net_profit():
    bars = fixture_bars(
        prices={(2, "AAPL"): 110},
        opens={(2, "AAPL"): 110},
    )
    factors = prepared_factors(bars, buys=(0,), score_zero=(1,))
    result = run_with(bars, factors, config(fee_pct=1, slippage_pct=1))
    trade = result.development.trade_ledger.query("ticker == 'AAPL'").iloc[0]
    gross = trade.shares * (110 - 100)
    assert trade.costs > 0
    assert trade.net_pnl == pytest.approx(gross - trade.costs)
    assert result.development.metrics["portfolio"]["total_costs"] > 0


def test_dividend_and_split_apply_to_existing_position():
    bars = fixture_bars(opens={(1, "AAPL"): 100, (3, "AAPL"): 55},
                        prices={(3, "AAPL"): 55})
    ex_date = sorted(bars.date.unique())[2]
    bars.loc[(bars.date == ex_date) & bars.ticker.eq("AAPL"), "stock_splits"] = 2
    bars.loc[(bars.date == ex_date) & bars.ticker.eq("AAPL"), "dividends"] = 1
    factors = prepared_factors(bars, buys=(0,), score_zero=(2,))
    dates = sorted(factors.date.unique())
    factors.loc[(factors.date == dates[1]) & factors.ticker.eq("AAPL"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"]] = True
    result = run_with(bars, factors)
    trade = result.development.trade_ledger.query("ticker == 'AAPL'").iloc[0]
    assert trade.shares == 100
    assert trade.entry_price == 50
    assert trade.dividends == 100
    assert trade.exit_price == 55
    assert trade.exit_reason == "DECISION_SELL"


def test_split_adjusts_held_stop_price():
    bars = fixture_bars(lows={(2, "AAPL"): 48.5})
    ex_date = sorted(bars.date.unique())[2]
    bars.loc[(bars.date == ex_date) & bars.ticker.eq("AAPL"), "stock_splits"] = 2
    result = run_with(bars, prepared_factors(bars))
    trade = result.development.trade_ledger.query("ticker == 'AAPL'").iloc[0]
    assert trade.exit_date == ex_date
    assert trade.shares == 100
    assert trade.exit_price == 49
    assert trade.exit_reason == "STOP_REACHED_INTRADAY"


@pytest.mark.parametrize(("opening", "low", "reason", "price"), [
    (100, 97, "STOP_REACHED_INTRADAY", 98),
    (96, 95, "STOP_GAP_OPEN", 96),
])
def test_existing_position_stops_on_touch_or_gap(opening, low, reason, price):
    bars = fixture_bars(opens={(2, "AAPL"): opening}, lows={(2, "AAPL"): low})
    result = run_with(bars, prepared_factors(bars))
    trade = result.development.trade_ledger.query("ticker == 'AAPL'").iloc[0]
    assert trade.exit_date == sorted(bars.date.unique())[2]
    assert trade.exit_reason == reason
    assert trade.exit_price == price


def test_unavailable_risk_or_factors_do_not_create_buys():
    bars = fixture_bars()
    factors = prepared_factors(bars, buys=(0,), risk_missing=(0,))
    dates = sorted(factors.date.unique())
    factors.loc[(factors.date == sorted(factors.date.unique())[0])
                & factors.ticker.eq("JPM"), "trend_pass"] = pd.NA
    factors.loc[(factors.date == dates[0]) & factors.ticker.eq("XOM"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"]] = False
    result = run_with(bars, factors)
    assert result.development.trade_ledger.empty
    reasons = set(result.development.events.reason_code)
    assert "RISK_UNAVAILABLE" in reasons
    assert "INSUFFICIENT_DATA" in reasons


def test_monthly_target_blocks_entries_until_new_month():
    bars = fixture_bars(
        days=40,
        prices={(2, "AAPL"): 120},
        opens={(1, "AAPL"): 100},
    )
    factors = prepared_factors(bars, buys=(0, 2))
    dates = sorted(factors.date.unique())
    # Keep AAPL open through the appreciation and make JPM the next candidate.
    factors.loc[(factors.date.isin(dates[1:3])) & factors.ticker.eq("AAPL"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"]] = True
    factors.loc[(factors.date == dates[2]) & factors.ticker.eq("JPM"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass",
                 "risk_pass"]] = True
    factors.loc[factors.ticker.eq("JPM") & factors.date.eq(dates[0]),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"]] = False
    factors.loc[factors.ticker.eq("XOM"), [
        "trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"
    ]] = False
    factors.loc[(factors.date == dates[22]) & factors.ticker.eq("JPM"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass",
                 "risk_pass"]] = True
    result = run_with(bars, factors, config(monthly_profit_target_pct=1))
    entries = result.development.trade_ledger
    assert not ((entries.ticker == "JPM") & (entries.entry_date == dates[3])).any()
    assert ((entries.ticker == "JPM") & (entries.entry_date == dates[23])).any()
    assert "MONTHLY_PROFIT_TARGET_REACHED" in set(result.development.events.reason_code)


def test_overall_drawdown_halts_entries_but_records_halt():
    bars = fixture_bars(
        days=40,
        prices={(2, "AAPL"): 90},
        lows={(2, "AAPL"): 89},
    )
    factors = prepared_factors(bars, buys=(0, 2))
    dates = sorted(factors.date.unique())
    factors.loc[(factors.date.isin(dates[1:3])) & factors.ticker.eq("AAPL"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"]] = True
    factors.loc[(factors.date == dates[2]) & factors.ticker.eq("JPM"),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass",
                 "risk_pass"]] = True
    factors.loc[factors.ticker.eq("JPM") & factors.date.eq(dates[0]),
                ["trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"]] = False
    factors.loc[factors.ticker.eq("XOM"), [
        "trend_pass", "momentum_pass", "market_direction_pass", "volume_pass"
    ]] = False
    result = run_with(bars, factors, config(max_overall_drawdown_pct=5))
    assert "MAX_OVERALL_DRAWDOWN_REACHED" in set(result.development.events.reason_code)
    assert not ((result.development.trade_ledger.ticker == "JPM")
                & (result.development.trade_ledger.entry_date == dates[3])).any()


def test_final_twenty_percent_dates_are_reported_separately():
    bars = fixture_bars(days=10)
    result = run_with(bars, prepared_factors(bars))
    dates = sorted(bars.date.unique())
    assert result.final_test_date_range == (dates[8], dates[9])
    assert result.final_test.start_date == dates[8]
    assert result.final_test.end_date == dates[9]
    assert result.development.end_date == dates[7]
    assert result.final_test.metrics["portfolio"]["net_profit"] == pytest.approx(
        result.final_test.equity_curve.equity.iloc[-1] - 10_000
    )
