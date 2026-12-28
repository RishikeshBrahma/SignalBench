"""Offline tests for the version 1 FastAPI endpoints."""

import pandas as pd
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
