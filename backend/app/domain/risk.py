"""Position sizing, long-stop evaluation, and entry risk gates.

Percentage settings use percentage points: 1.0 means 1%, 20.0 means 20%.
This module reports calculations and gates. A backtester owns execution.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from math import isfinite
from numbers import Real


@dataclass(frozen=True)
class PositionSize:
    entry_price: float
    atr_14: float
    stop_price: float
    risk_budget: float
    risk_per_share: float
    allowed_quantity: int
    reason_code: str
    reason_message: str


@dataclass(frozen=True)
class StopEvaluation:
    triggered: bool
    stop_price: float
    exit_price: float | None
    reason_code: str
    reason_message: str


@dataclass(frozen=True)
class EntryRiskGates:
    entries_allowed: bool
    overall_drawdown_pct: float
    max_overall_drawdown_pct: float | None
    monthly_profit_pct: float
    monthly_profit_target_pct: float | None
    monthly_target_reached: bool
    reason_codes: tuple[str, ...]
    reason_messages: tuple[str, ...]


def _number(value: object, name: str, *, positive: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite numeric value")
    number = float(value)
    if not isfinite(number) or (number <= 0 if positive else number < 0):
        qualifier = "positive" if positive else "nonnegative"
        raise ValueError(f"{name} must be finite and {qualifier}")
    return number


def _limit(value: object, name: str, *, allow_none: bool = True) -> float | None:
    if value is None and allow_none:
        return None
    return _number(value, name, positive=False)


def size_long_position(
    *,
    current_equity: float,
    available_cash: float,
    entry_price: float,
    atr_14: float,
    risk_per_trade_pct: float = 1.0,
) -> PositionSize:
    """Size shares using 1% equity risk and a 2 x ATR14 stop by default.

    risk_per_trade_pct is in percentage points. Cash and planned stop loss
    both cap shares. Costs, slippage, and fractional shares are excluded.
    """
    equity = _number(current_equity, "current_equity")
    cash = _number(available_cash, "available_cash")
    entry = _number(entry_price, "entry_price")
    atr = _number(atr_14, "atr_14")
    risk_pct = _limit(risk_per_trade_pct, "risk_per_trade_pct", allow_none=False)
    if risk_pct == 0:
        raise ValueError("risk_per_trade_pct must be greater than zero")

    decimal_entry = Decimal(str(entry))
    decimal_atr = Decimal(str(atr))
    decimal_stop = decimal_entry - Decimal(2) * decimal_atr
    if decimal_stop <= 0:
        raise ValueError("2 x atr_14 must leave a positive stop_price below entry_price")
    decimal_risk_per_share = decimal_entry - decimal_stop
    decimal_budget = Decimal(str(equity)) * Decimal(str(risk_pct)) / Decimal(100)
    decimal_cash = Decimal(str(cash))
    by_risk = int((decimal_budget / decimal_risk_per_share).to_integral_value(rounding=ROUND_FLOOR))
    by_cash = int((decimal_cash / decimal_entry).to_integral_value(rounding=ROUND_FLOOR))
    quantity = min(by_risk, by_cash)

    while quantity and (
        Decimal(quantity) * decimal_entry > decimal_cash
        or Decimal(quantity) * decimal_risk_per_share > decimal_budget
    ):
        quantity -= 1

    if quantity == 0:
        code = "ZERO_ALLOWED_QUANTITY"
        message = "No whole share fits within cash or the per-trade risk budget."
    elif by_cash < by_risk:
        code = "SIZED_BY_CASH"
        message = f"Allowed {quantity} whole shares, limited by available cash."
    elif by_risk < by_cash:
        code = "SIZED_BY_RISK_BUDGET"
        message = f"Allowed {quantity} whole shares, limited by the per-trade risk budget."
    else:
        code = "SIZED_BY_CASH_AND_RISK"
        message = f"Allowed {quantity} whole shares within cash and the per-trade risk budget."

    return PositionSize(
        entry_price=entry,
        atr_14=atr,
        stop_price=float(decimal_stop),
        risk_budget=float(decimal_budget),
        risk_per_share=float(decimal_risk_per_share),
        allowed_quantity=quantity,
        reason_code=code,
        reason_message=message,
    )


def evaluate_long_stop(
    *, stop_price: float, next_open: float, next_low: float
) -> StopEvaluation:
    """Apply next-session stop rules. Gaps through a stop can exceed planned loss."""
    stop = _number(stop_price, "stop_price")
    opening = _number(next_open, "next_open")
    low = _number(next_low, "next_low")
    if low > opening:
        raise ValueError("next_low cannot be above next_open")
    if opening <= stop:
        return StopEvaluation(
            True, stop, opening, "STOP_GAP_OPEN",
            "The session opened at or below the stop. Use the opening price; the gap can make realized loss exceed planned risk.",
        )
    if low <= stop:
        return StopEvaluation(
            True, stop, stop, "STOP_REACHED_INTRADAY",
            "The session low reached the stop. Use the stop price as the simulated exit.",
        )
    return StopEvaluation(
        False, stop, None, "STOP_NOT_REACHED",
        "The session neither opened at nor traded down to the stop.",
    )


def evaluate_entry_risk_gates(
    *,
    current_equity: float,
    equity_peak: float,
    month_start_equity: float,
    max_overall_drawdown_pct: float | None,
    monthly_profit_target_pct: float | None,
    monthly_target_already_reached: bool = False,
) -> EntryRiskGates:
    """Report whether new entries are allowed.

    Limit settings are required arguments. Pass None explicitly to disable a
    gate. Percentage values use percentage points. Carry the monthly latch
    forward after it first trips and reset it at the start of the next month.
    """
    current = _number(current_equity, "current_equity")
    peak = _number(equity_peak, "equity_peak")
    month_start = _number(month_start_equity, "month_start_equity")
    if peak < current:
        raise ValueError("equity_peak must be at least current_equity")
    if not isinstance(monthly_target_already_reached, bool):
        raise ValueError("monthly_target_already_reached must be boolean")
    max_drawdown = _limit(max_overall_drawdown_pct, "max_overall_drawdown_pct")
    target = _limit(monthly_profit_target_pct, "monthly_profit_target_pct")

    drawdown = 100 * (peak - current) / peak
    monthly_profit = 100 * (current - month_start) / month_start
    target_reached = target is not None and (
        monthly_target_already_reached or monthly_profit >= target
    )
    reasons: list[tuple[str, str]] = []
    if max_drawdown is not None and drawdown >= max_drawdown:
        reasons.append((
            "MAX_OVERALL_DRAWDOWN_REACHED",
            f"Overall drawdown is {drawdown:.4g}%, at or above the {max_drawdown:g}% limit. New entries are halted.",
        ))
    if target_reached:
        reasons.append((
            "MONTHLY_PROFIT_TARGET_REACHED",
            f"The monthly profit target of {target:g}% has been reached. New entries are blocked until next month.",
        ))
    return EntryRiskGates(
        entries_allowed=not reasons,
        overall_drawdown_pct=drawdown,
        max_overall_drawdown_pct=max_drawdown,
        monthly_profit_pct=monthly_profit,
        monthly_profit_target_pct=target,
        monthly_target_reached=bool(target_reached),
        reason_codes=tuple(code for code, _ in reasons),
        reason_messages=tuple(message for _, message in reasons),
    )
