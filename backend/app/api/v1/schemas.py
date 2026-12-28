"""Typed request and response shapes for the version 1 API."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...domain.data_loader import STOCKS


class HealthResponse(BaseModel):
    status: str


class SymbolsResponse(BaseModel):
    tradeable_symbols: list[str]
    benchmark_symbol: str


class DataSummaryResponse(BaseModel):
    row_count: int
    date_range: list[str]
    counts_by_ticker: dict[str, int]
    columns: list[str]
    has_dividends: bool
    has_stock_splits: bool


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_symbols: list[str] = Field(min_length=1)
    starting_equity: float = Field(gt=0, allow_inf_nan=False)
    fee_pct: float = Field(ge=0, allow_inf_nan=False, description="Percentage points")
    slippage_pct: float = Field(
        ge=0, lt=100, allow_inf_nan=False, description="Percentage points"
    )
    monthly_profit_target_pct: float = Field(
        ge=0, allow_inf_nan=False, description="Percentage points"
    )
    max_overall_drawdown_pct: float = Field(
        ge=0, allow_inf_nan=False, description="Percentage points"
    )
    max_atr_pct: float = Field(ge=0, allow_inf_nan=False, description="Percentage points")

    @field_validator("selected_symbols")
    @classmethod
    def only_tradeable_symbols(cls, value: list[str]) -> list[str]:
        invalid = sorted(set(value) - set(STOCKS))
        if invalid:
            raise ValueError(
                f"Unsupported tradeable symbol(s): {', '.join(invalid)}. "
                f"Choose from {', '.join(STOCKS)}."
            )
        if len(value) != len(set(value)):
            raise ValueError("selected_symbols cannot contain duplicates")
        return value


class BacktestSegmentResponse(BaseModel):
    name: str
    start_date: datetime
    end_date: datetime
    metrics: dict[str, Any]
    trade_ledger: list[dict[str, Any]]
    equity_curve: list[dict[str, Any]]
    events: list[dict[str, Any]]
    open_positions: list[dict[str, Any]]


class BenchmarkReferenceResponse(BaseModel):
    ticker: str
    label: str
    available: bool
    date_range: list[datetime]
    return_pct: float | None
    reason_code: str | None
    reason_message: str | None


class BacktestResponse(BaseModel):
    selected_symbols: list[str]
    configuration: dict[str, Any]
    final_test_date_range: list[datetime]
    benchmark_reference: BenchmarkReferenceResponse
    development: BacktestSegmentResponse
    final_test: BacktestSegmentResponse


__all__ = [
    "BacktestRequest",
    "BacktestResponse",
    "BacktestSegmentResponse",
    "BenchmarkReferenceResponse",
    "DataSummaryResponse",
    "HealthResponse",
    "SymbolsResponse",
]
