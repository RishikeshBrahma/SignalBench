"""Typed request and response shapes for the version 1 API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...domain.data_loader import STOCKS
from ...domain.decisions import Action, DIRECTIONAL_FACTORS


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


class SignalPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_symbols: list[str] = Field(min_length=1)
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


class BacktestRequest(SignalPreviewRequest):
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


class DecisionResponse(BaseModel):
    ticker: str
    signal_date: datetime
    action: Action
    directional_score: int | None
    directional_max: int = len(DIRECTIONAL_FACTORS)
    factor_statuses: dict[str, bool | None]
    risk_pass: bool | None
    reason_code: str
    reason_message: str


class PreviewSignal(DecisionResponse):
    action: Literal["BUY", "STAY_OUT"]


class SignalPreviewResponse(BaseModel):
    holding: Literal[False]
    next_session_available: bool
    signals: list[PreviewSignal]


class DecisionLogEntry(DecisionResponse):
    first_open_signal: bool
    outcome: Literal["STAYED_OUT", "HELD", "ENTERED", "BLOCKED", "EXITED",
                     "STOP_PREEMPTED", "NO_NEXT_SESSION"]
    outcome_date: datetime | None
    outcome_code: str | None
    outcome_message: str | None


class BacktestSegmentResponse(BaseModel):
    name: str
    start_date: datetime
    end_date: datetime
    metrics: dict[str, Any]
    trade_ledger: list[dict[str, Any]]
    equity_curve: list[dict[str, Any]]
    events: list[dict[str, Any]]
    decision_log: list[DecisionLogEntry]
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
    "PreviewSignal",
    "SignalPreviewRequest",
    "SignalPreviewResponse",
    "SymbolsResponse",
]
