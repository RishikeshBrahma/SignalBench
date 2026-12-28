"""Version 1 API routes. Domain calculations stay in the domain modules."""

from dataclasses import asdict
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from ...domain.backtest import BacktestConfig, BacktestSegment, run_backtest
from ...domain.data_loader import BENCHMARK, STOCKS
from ...domain.decisions import decide
from ...domain.factors import calculate_factors
from ...repositories.csv_market_data import CsvMarketDataRepository
from .schemas import (
    BacktestRequest,
    BacktestResponse,
    BacktestSegmentResponse,
    BenchmarkReferenceResponse,
    DataSummaryResponse,
    HealthResponse,
    PreviewSignal,
    SignalPreviewRequest,
    SignalPreviewResponse,
    SymbolsResponse,
)

router = APIRouter()


def get_market_data_repository() -> CsvMarketDataRepository:
    return CsvMarketDataRepository()


def load_market_data(repository: CsvMarketDataRepository) -> pd.DataFrame:
    try:
        return repository.load()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Local market data could not be loaded: {exc}",
        ) from None


def _json_value(value: Any) -> Any:
    if value is None or value is pd.NA:
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item") and callable(value.item):
        value = value.item()
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [
        {str(key): _json_value(value) for key, value in record.items()}
        for record in frame.to_dict(orient="records")
    ]


def _segment_response(segment: BacktestSegment) -> BacktestSegmentResponse:
    return BacktestSegmentResponse(
        name=segment.name,
        start_date=segment.start_date.to_pydatetime(),
        end_date=segment.end_date.to_pydatetime(),
        metrics=_json_value(segment.metrics),
        trade_ledger=_records(segment.trade_ledger),
        equity_curve=_records(segment.equity_curve),
        events=_records(segment.events),
        decision_log=_records(segment.decision_log),
        open_positions=_records(segment.open_positions),
    )


@router.get("/health", response_model=HealthResponse, tags=["health"])
def api_health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/symbols", response_model=SymbolsResponse, tags=["market data"])
def symbols() -> SymbolsResponse:
    return SymbolsResponse(tradeable_symbols=list(STOCKS), benchmark_symbol=BENCHMARK)


@router.get("/data/summary", response_model=DataSummaryResponse, tags=["market data"])
def data_summary(
    repository: CsvMarketDataRepository = Depends(get_market_data_repository),
) -> DataSummaryResponse:
    bars = load_market_data(repository)
    counts = {str(key): int(value) for key, value in bars.groupby("ticker").size().items()}
    return DataSummaryResponse(
        row_count=len(bars),
        date_range=[
            pd.Timestamp(bars["date"].min()).date().isoformat(),
            pd.Timestamp(bars["date"].max()).date().isoformat(),
        ],
        counts_by_ticker=counts,
        columns=[str(column) for column in bars.columns],
        has_dividends="dividends" in bars.columns,
        has_stock_splits="stock_splits" in bars.columns,
    )


def _selected_bars(repository: CsvMarketDataRepository, symbols: list[str]) -> pd.DataFrame:
    bars = load_market_data(repository)
    return bars.loc[bars["ticker"].isin([*symbols, BENCHMARK])].copy()


@router.post("/signals/latest", response_model=SignalPreviewResponse, tags=["signals"])
def latest_signals(
    request: SignalPreviewRequest,
    repository: CsvMarketDataRepository = Depends(get_market_data_repository),
) -> SignalPreviewResponse:
    """Preview each stock's last completed historical bar from a flat position."""
    bars = _selected_bars(repository, request.selected_symbols)
    try:
        factors = calculate_factors(bars, max_atr_pct=request.max_atr_pct)
        # calculate_factors returns stock sessions in chronological order.
        latest = factors.drop_duplicates("ticker", keep="last").set_index("ticker", drop=False)
        signals = [
            PreviewSignal(**asdict(decide(latest.loc[ticker], holding=False)))
            for ticker in request.selected_symbols
        ]
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=500, detail=f"Cannot preview local data: {exc}") from None
    # The last bar for each stock has no subsequent open in the dataset.
    return SignalPreviewResponse(holding=False, next_session_available=False, signals=signals)


@router.post("/backtests", response_model=BacktestResponse, tags=["backtests"])
def create_backtest(
    request: BacktestRequest,
    repository: CsvMarketDataRepository = Depends(get_market_data_repository),
) -> BacktestResponse:
    selected = _selected_bars(repository, request.selected_symbols)
    config = BacktestConfig(
        starting_equity=request.starting_equity,
        fee_pct=request.fee_pct,
        slippage_pct=request.slippage_pct,
        monthly_profit_target_pct=request.monthly_profit_target_pct,
        max_overall_drawdown_pct=request.max_overall_drawdown_pct,
        max_atr_pct=request.max_atr_pct,
    )
    try:
        result = run_backtest(selected, config)
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Backtest could not run on the local market data: {exc}",
        ) from None
    development = _segment_response(result.development)
    final_test = _segment_response(result.final_test)
    benchmark_reference = result.benchmark_reference
    for segment in (development, final_test):
        segment.metrics["by_ticker"] = {
            ticker: metrics
            for ticker, metrics in segment.metrics.get("by_ticker", {}).items()
            if ticker in request.selected_symbols
        }
    return BacktestResponse(
        selected_symbols=request.selected_symbols,
        configuration=asdict(result.config),
        final_test_date_range=[
            result.final_test_date_range[0].to_pydatetime(),
            result.final_test_date_range[1].to_pydatetime(),
        ],
        benchmark_reference=BenchmarkReferenceResponse(
            ticker=benchmark_reference.ticker,
            label=benchmark_reference.label,
            available=benchmark_reference.available,
            date_range=[
                benchmark_reference.date_range[0].to_pydatetime(),
                benchmark_reference.date_range[1].to_pydatetime(),
            ],
            return_pct=benchmark_reference.return_pct,
            reason_code=benchmark_reference.reason_code,
            reason_message=benchmark_reference.reason_message,
        ),
        development=development,
        final_test=final_test,
    )
