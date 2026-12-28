"""Offline tests for the version 1 FastAPI endpoints."""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.api.v1.routes import get_market_data_repository


def sample_bars(days=10):
    dates = pd.bdate_range("2025-01-02", periods=days)
    rows = []
    for date in dates:
        for ticker, close in (
            ("AAPL", 100.0), ("JPM", 50.0), ("XOM", 25.0), ("^GSPC", 500.0)
        ):
            rows.append({
                "date": date,
                "ticker": ticker,
                "open": close,
                "high": close + 1,
                "low": close - 1,
                "close": close,
                "adj_close": close,
                "volume": 100,
                "is_benchmark": ticker == "^GSPC",
                "dividends": 0.0,
                "stock_splits": 0.0,
            })
    return pd.DataFrame(rows)


class SampleRepository:
    def load(self):
        return sample_bars()


class FailedRepository:
    def load(self):
        raise OSError("test market data file is missing")


def client_with(repository):
    app.dependency_overrides[get_market_data_repository] = lambda: repository
    return TestClient(app)


def test_versioned_and_existing_health_endpoints():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_symbols_and_data_summary():
    with client_with(SampleRepository()) as client:
        symbols = client.get("/api/v1/symbols")
        summary = client.get("/api/v1/data/summary")
    app.dependency_overrides.clear()
    assert symbols.status_code == 200
    assert symbols.json() == {
        "tradeable_symbols": ["AAPL", "JPM", "XOM"],
        "benchmark_symbol": "^GSPC",
    }
    assert summary.status_code == 200
    body = summary.json()
    assert body["row_count"] == 40
    assert body["counts_by_ticker"] == {
        "AAPL": 10, "JPM": 10, "XOM": 10, "^GSPC": 10
    }
    assert body["columns"][-2:] == ["dividends", "stock_splits"]
    assert body["has_dividends"] and body["has_stock_splits"]


def rising_bars(days):
    bars = sample_bars(days)
    rising = bars.ticker.isin(["AAPL", "^GSPC"])
    bars.loc[rising, "adj_close"] += bars.loc[rising].groupby("ticker").cumcount()
    return bars


def test_latest_signals_use_each_last_bar_flat_state_and_requested_atr_limit():
    bars = rising_bars(205)
    dates = sorted(bars.date.unique())
    # Three passes with flat volume. JPM has one pass and ends one session earlier.
    bars = bars.loc[~(bars.ticker.eq("JPM") & bars.date.eq(dates[-1]))]

    class History:
        def load(self):
            return bars.iloc[::-1]

    request = {"selected_symbols": ["JPM", "AAPL"], "max_atr_pct": 5}
    try:
        with client_with(History()) as client:
            response = client.post("/api/v1/signals/latest", json=request)
            strict = client.post("/api/v1/signals/latest", json={**request, "max_atr_pct": 0})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["holding"] is False and body["next_session_available"] is False
    jpm, aapl = body["signals"]
    assert (jpm["ticker"], jpm["action"]) == ("JPM", "STAY_OUT")
    assert pd.Timestamp(jpm["signal_date"]) == dates[-2]
    assert (aapl["ticker"], aapl["action"]) == ("AAPL", "BUY")
    assert pd.Timestamp(aapl["signal_date"]) == dates[-1]
    assert (aapl["directional_score"], aapl["directional_max"]) == (3, 4)
    assert aapl["factor_statuses"] == {
        "trend_pass": True, "momentum_pass": True,
        "market_direction_pass": True, "volume_pass": False,
    }
    assert aapl["risk_pass"] is True
    assert aapl["reason_code"] == "ENTRY_CONFIRMED" and aapl["reason_message"]
    blocked = strict.json()["signals"][1]
    assert blocked["action"] == "STAY_OUT" and blocked["reason_code"] == "RISK_FAILED"


def test_preview_preserves_unavailable_factors_and_score():
    try:
        with client_with(SampleRepository()) as client:
            response = client.post("/api/v1/signals/latest", json={
                "selected_symbols": ["XOM"], "max_atr_pct": 4,
            })
    finally:
        app.dependency_overrides.clear()
    signal, = response.json()["signals"]
    assert signal["action"] == "STAY_OUT"
    assert signal["reason_code"] == "INSUFFICIENT_DATA"
    assert signal["directional_score"] is None and signal["risk_pass"] is None
    assert list(signal["factor_statuses"].values()) == [None] * 4


def test_last_close_buy_serializes_without_an_execution_or_invented_date():
    class History:
        def load(self):
            # Market direction becomes available only on the last close.
            return rising_bars(200)

    try:
        with client_with(History()) as client:
            response = client.post("/api/v1/backtests", json={
                "selected_symbols": ["AAPL"], "max_atr_pct": 5, "starting_equity": 10000,
                "fee_pct": 0, "slippage_pct": 0, "monthly_profit_target_pct": 10,
                "max_overall_drawdown_pct": 15,
            })
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    final = response.json()["final_test"]
    last = final["decision_log"][-1]
    assert last["signal_date"] == final["end_date"]
    assert last["action"] == "BUY" and last["outcome"] == "NO_NEXT_SESSION"
    assert last["outcome_date"] is None
    assert not final["trade_ledger"] and not final["open_positions"]


@pytest.mark.parametrize("override", [
    {"selected_symbols": ["AAPL", "^GSPC"]}, {"selected_symbols": []},
    {"selected_symbols": ["JPM", "JPM"]}, {"max_atr_pct": -1}, {"holding": True},
])
def test_preview_rejects_invalid_inputs(override):
    with TestClient(app) as client:
        response = client.post("/api/v1/signals/latest", json={
            "selected_symbols": ["AAPL"], "max_atr_pct": 3, **override,
        })
    assert response.status_code == 422


def test_backtest_response_serializes_config_and_both_segments():
    request = {
        "selected_symbols": ["AAPL", "XOM"],
        "starting_equity": 10_000,
        "fee_pct": 0.1,
        "slippage_pct": 0.2,
        "monthly_profit_target_pct": 5,
        "max_overall_drawdown_pct": 20,
        "max_atr_pct": 4,
    }
    with client_with(SampleRepository()) as client:
        response = client.post("/api/v1/backtests", json=request)
    app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["selected_symbols"] == ["AAPL", "XOM"]
    assert body["configuration"] == {
        **{key: value for key, value in request.items() if key != "selected_symbols"},
        "risk_per_trade_pct": 1.0,
    }
    assert body["final_test_date_range"] == [
        body["final_test"]["start_date"], body["final_test"]["end_date"]
    ]
    assert body["benchmark_reference"]["ticker"] == "^GSPC"
    assert body["benchmark_reference"]["label"] == "S&P 500 price-index reference"
    assert body["benchmark_reference"]["available"] is True
    assert body["benchmark_reference"]["date_range"] == body["final_test_date_range"]
    assert body["benchmark_reference"]["return_pct"] == 0
    for segment_name in ("development", "final_test"):
        segment = body[segment_name]
        assert segment["trade_ledger"] == []
        assert segment["equity_curve"]
        assert set(segment["metrics"]["by_ticker"]) == {"AAPL", "XOM"}
        assert segment["metrics"]["portfolio"]["total_costs"] == 0
        assert isinstance(segment["open_positions"], list)
        log = segment["decision_log"]
        assert {item["ticker"] for item in log} == {"AAPL", "XOM"}
        assert all(item["directional_score"] is None and item["action"] == "STAY_OUT"
                   for item in log)
        assert sum(item["first_open_signal"] for item in log) == (
            2 if segment_name == "final_test" else 0
        )


def test_unsupported_symbols_and_benchmark_are_rejected():
    base = {
        "starting_equity": 10_000,
        "fee_pct": 0,
        "slippage_pct": 0,
        "monthly_profit_target_pct": 5,
        "max_overall_drawdown_pct": 20,
        "max_atr_pct": 4,
    }
    with TestClient(app) as client:
        unknown = client.post(
            "/api/v1/backtests", json={**base, "selected_symbols": ["MSFT"]}
        )
        benchmark = client.post(
            "/api/v1/backtests", json={**base, "selected_symbols": ["^GSPC"]}
        )
    assert unknown.status_code == 422
    assert "Unsupported tradeable symbol" in unknown.text
    assert benchmark.status_code == 422
    assert "^GSPC" in benchmark.text


def test_missing_or_invalid_required_settings_return_422():
    base = {
        "selected_symbols": ["AAPL"],
        "starting_equity": 10_000,
        "fee_pct": 0,
        "slippage_pct": 0,
        "monthly_profit_target_pct": 5,
        "max_overall_drawdown_pct": 20,
        "max_atr_pct": 4,
    }
    with TestClient(app) as client:
        missing = client.post(
            "/api/v1/backtests",
            json={key: value for key, value in base.items() if key != "starting_equity"},
        )
        invalid = client.post(
            "/api/v1/backtests", json={**base, "slippage_pct": 100}
        )
        bad_drawdown = client.post(
            "/api/v1/backtests", json={**base, "max_overall_drawdown_pct": -1}
        )
    assert missing.status_code == 422
    assert "starting_equity" in missing.text
    assert invalid.status_code == 422
    assert "slippage_pct" in invalid.text
    assert bad_drawdown.status_code == 422
    assert "max_overall_drawdown_pct" in bad_drawdown.text


def test_dataset_loading_failure_returns_useful_server_error_without_traceback():
    with client_with(FailedRepository()) as client:
        response = client.get("/api/v1/data/summary")
    app.dependency_overrides.clear()
    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Local market data could not be loaded: test market data file is missing"
    )
    assert "Traceback" not in response.text
