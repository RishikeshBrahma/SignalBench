"""Chronological open-fill simulation using the existing factor, decision, and risk modules."""

from dataclasses import asdict, dataclass, replace
from math import floor, isfinite
from typing import Any

import pandas as pd

from .data_loader import BENCHMARK, STOCKS
from .decisions import Decision, decide
from .factors import calculate_factors
from .metrics import summarize_performance
from .risk import evaluate_entry_risk_gates, evaluate_long_stop, size_long_position

FINAL_TEST_FRACTION = 0.20
TRADE_COLUMNS = [
    "ticker", "signal_date", "entry_date", "entry_price", "exit_date", "exit_price",
    "shares", "costs", "dividends", "net_pnl", "exit_reason",
]
EVENT_COLUMNS = ["date", "ticker", "event_type", "reason_code", "reason_message"]


@dataclass(frozen=True)
class BacktestConfig:
    """All final-run assumptions are explicit; percentage settings are percentage points."""

    starting_equity: float
    fee_pct: float
    slippage_pct: float
    monthly_profit_target_pct: float
    max_overall_drawdown_pct: float
    max_atr_pct: float
    risk_per_trade_pct: float = 1.0

    def __post_init__(self) -> None:
        for name in (
            "starting_equity", "fee_pct", "slippage_pct",
            "monthly_profit_target_pct", "max_overall_drawdown_pct",
            "max_atr_pct", "risk_per_trade_pct",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a finite number")
            invalid_boundary = value <= 0 if name == "starting_equity" else value < 0
            if not isfinite(value) or invalid_boundary:
                raise ValueError(f"{name} must be finite and positive" if name == "starting_equity"
                                 else f"{name} must be finite and nonnegative")
        if self.slippage_pct >= 100:
            raise ValueError("slippage_pct must be below 100%")


@dataclass(frozen=True)
class BacktestSegment:
    name: str
    start_date: pd.Timestamp | None
    end_date: pd.Timestamp | None
    equity_curve: pd.DataFrame
    trade_ledger: pd.DataFrame
    events: pd.DataFrame
    open_positions: pd.DataFrame
    metrics: dict[str, Any]
    decision_log: pd.DataFrame


@dataclass(frozen=True)
class BacktestResult:
    development: BacktestSegment
    final_test: BacktestSegment
    final_test_date_range: tuple[pd.Timestamp, pd.Timestamp]
    benchmark_reference: "BenchmarkReference"
    config: BacktestConfig


@dataclass(frozen=True)
class BenchmarkReference:
    """Standalone ^GSPC adjusted-close reference for the exact final-test dates."""

    ticker: str
    label: str
    available: bool
    date_range: tuple[pd.Timestamp, pd.Timestamp]
    return_pct: float | None
    reason_code: str | None = None
    reason_message: str | None = None


def _benchmark_price_index_reference(
    bars: pd.DataFrame,
    date_range: tuple[pd.Timestamp, pd.Timestamp],
) -> BenchmarkReference:
    """Calculate a close-to-close reference without extending either date boundary."""
    start_date, end_date = date_range
    label = "S&P 500 price-index reference"

    def unavailable(date: pd.Timestamp, detail: str) -> BenchmarkReference:
        return BenchmarkReference(
            ticker=BENCHMARK,
            label=label,
            available=False,
            date_range=date_range,
            return_pct=None,
            reason_code="BENCHMARK_ENDPOINT_UNAVAILABLE",
            reason_message=(
                f"^GSPC adjusted_close is unavailable on {date.date().isoformat()} "
                f"({detail}); the reference return is unavailable."
            ),
        )

    if "adj_close" not in bars.columns:
        return unavailable(start_date, "the adjusted-close column is missing")

    benchmark = bars.loc[bars["ticker"].eq(BENCHMARK), ["date", "adj_close"]].copy()
    benchmark["date"] = pd.to_datetime(benchmark["date"], errors="coerce")
    prices: list[float] = []
    for date in date_range:
        exact_date_rows = benchmark.loc[benchmark["date"].eq(date), "adj_close"]
        if len(exact_date_rows) != 1:
            return unavailable(date, "there is no unique benchmark row for the exact date")
        price = pd.to_numeric(exact_date_rows.iloc[0], errors="coerce")
        if pd.isna(price) or not isfinite(float(price)) or float(price) <= 0:
            return unavailable(date, "the adjusted-close value is missing or invalid")
        prices.append(float(price))

    return BenchmarkReference(
        ticker=BENCHMARK,
        label=label,
        available=True,
        date_range=date_range,
        return_pct=(prices[1] / prices[0] - 1) * 100,
    )


def _empty_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _float(row: pd.Series, name: str, default: float = 0.0) -> float:
    value = row.get(name, default)
    return default if pd.isna(value) else float(value)


def _event(events: list[dict[str, Any]], date, ticker, event_type, code, message) -> None:
    events.append({
        "date": pd.Timestamp(date), "ticker": ticker, "event_type": event_type,
        "reason_code": code, "reason_message": message,
    })


def _gate(current, peak, month_start, config, monthly_latched):
    return evaluate_entry_risk_gates(
        current_equity=current,
        equity_peak=peak,
        month_start_equity=month_start,
        max_overall_drawdown_pct=config.max_overall_drawdown_pct,
        monthly_profit_target_pct=config.monthly_profit_target_pct,
        monthly_target_already_reached=monthly_latched,
    )


def _simulate(
    factors: pd.DataFrame,
    session_dates: list[pd.Timestamp],
    start: int,
    stop: int,
    config: BacktestConfig,
    *,
    first_open_signal: bool,
) -> BacktestSegment:
    dates = session_dates[start:stop]
    if not dates:
        raise ValueError("Each backtest segment must contain at least one session")

    factor_rows = {
        (pd.Timestamp(row["date"]), row["ticker"]): row
        for _, row in factors.iterrows()
    }
    cash = float(config.starting_equity)
    positions: dict[str, dict[str, Any]] = {}
    realized = {ticker: 0.0 for ticker in STOCKS}
    costs_by_ticker = {ticker: 0.0 for ticker in STOCKS}
    total_costs = 0.0
    peak = cash
    month_start_equity = cash
    active_month = dates[0].to_period("M")
    monthly_latched = False
    overall_halted = False
    pending_sells: list[Decision] = []
    pending_buys: list[Decision] = []
    trades: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    curve: list[dict[str, Any]] = []
    # A new log per account keeps the prior close's fresh final-test decision
    # separate from the development decision on that same date.
    decisions: dict[tuple[pd.Timestamp, str], dict[str, Any]] = {}

    def record(decision: Decision) -> None:
        # A queued signal is resolved below when execution or rejection occurs.
        outcome = {"STAY_OUT": "STAYED_OUT", "HOLD": "HELD"}.get(
            decision.action, "NO_NEXT_SESSION"
        )
        decisions[decision.signal_date, decision.ticker] = {
            **asdict(decision),
            "first_open_signal": decision.signal_date < dates[0],
            "outcome": outcome,
            "outcome_date": None if outcome == "NO_NEXT_SESSION" else decision.signal_date,
            "outcome_code": None,
            "outcome_message": None,
        }

    def entry_event(decision: Decision, day: pd.Timestamp, event_type: str,
                    code: str, message: str) -> None:
        _event(events, day, decision.ticker, event_type, code, message)
        decisions[decision.signal_date, decision.ticker].update(
            outcome="ENTERED" if event_type == "ENTRY" else "BLOCKED",
            outcome_date=day, outcome_code=code, outcome_message=message,
        )

    def close_position(ticker: str, raw_exit: float, day: pd.Timestamp, reason: str) -> None:
        nonlocal cash, total_costs
        position = positions.pop(ticker)
        quantity = position["shares"]
        slip_rate = config.slippage_pct / 100
        fill_price = raw_exit * (1 - slip_rate)
        fee = fill_price * quantity * config.fee_pct / 100
        exit_slippage = (raw_exit - fill_price) * quantity
        exit_costs = fee + exit_slippage
        cash += fill_price * quantity - fee
        total_costs += exit_costs
        costs_by_ticker[ticker] += exit_costs
        net = (
            quantity * (raw_exit - position["entry_reference_price"])
            + position["dividends"] - position["entry_costs"] - exit_costs
        )
        realized[ticker] += net
        trades.append({
            "ticker": ticker,
            "signal_date": position["signal_date"],
            "entry_date": position["entry_date"],
            "entry_price": position["entry_reference_price"],
            "exit_date": day,
            "exit_price": raw_exit,
            "shares": quantity,
            "costs": position["entry_costs"] + exit_costs,
            "dividends": position["dividends"],
            "net_pnl": net,
            "exit_reason": reason,
        })
        message = f"Closed {quantity:g} shares at {raw_exit:.6g}."
        _event(events, day, ticker, "EXIT", reason, message)
        # A stop can preempt a queued SELL. A standalone stop is an event,
        # never an extra close-of-session decision.
        for sell in pending_sells:
            if sell.ticker == ticker:
                decisions[sell.signal_date, ticker].update(
                    outcome="EXITED" if reason == "DECISION_SELL" else "STOP_PREEMPTED",
                    outcome_date=day, outcome_code=reason, outcome_message=message,
                )

    if first_open_signal and start > 0:
        prior_date = session_dates[start - 1]
        prior_rows = factors.loc[
            (factors["date"] == prior_date) & factors["ticker"].isin(STOCKS)
        ]
        prior_gate = _gate(
            config.starting_equity, config.starting_equity, config.starting_equity,
            config, False,
        )
        for _, row in prior_rows.iterrows():
            decision = decide(row, holding=False)
            record(decision)
            if decision.action == "BUY" and prior_gate.entries_allowed:
                pending_buys.append(decision)
            elif decision.action == "BUY":
                entry_event(decision, prior_date, "ENTRY_REJECTED",
                            prior_gate.reason_codes[0], prior_gate.reason_messages[0])

    for day in dates:
        if day.to_period("M") != active_month:
            active_month = day.to_period("M")
            monthly_latched = False
            month_start_equity = (
                float(curve[-1]["equity"]) if curve else config.starting_equity
            )

        day_rows = {
            ticker: factor_rows[(day, ticker)]
            for ticker in STOCKS
            if (day, ticker) in factor_rows
        }

        # Apply corporate actions to positions owned before today's open.
        for ticker, position in list(positions.items()):
            row = day_rows.get(ticker)
            if row is None:
                continue
            ratio = _float(row, "stock_splits")
            if ratio > 0:
                position["shares"] *= ratio
                position["stop_price"] /= ratio
                position["entry_reference_price"] /= ratio
            dividend = _float(row, "dividends")
            if dividend > 0:
                credit = position["shares"] * dividend
                cash += credit
                position["dividends"] += credit

        # Stops take priority over a normal sell signal at the same open.
        for ticker in list(positions):
            row = day_rows.get(ticker)
            if row is None:
                continue
            stopped = evaluate_long_stop(
                stop_price=positions[ticker]["stop_price"],
                next_open=float(row["open"]),
                next_low=float(row["low"]),
            )
            if stopped.triggered:
                close_position(ticker, stopped.exit_price, day, stopped.reason_code)

        for decision in pending_sells:
            if decision.ticker in positions and decision.ticker in day_rows:
                close_position(decision.ticker, float(day_rows[decision.ticker]["open"]),
                               day, "DECISION_SELL")
        pending_sells = []

        # Split available cash equally before considering any candidate's risk cap.
        candidates = [decision for decision in pending_buys if decision.ticker not in positions]
        pending_buys = []
        open_holdings_value = sum(
            position["shares"] * float(day_rows[ticker]["open"])
            for ticker, position in positions.items()
            if ticker in day_rows
        )
        open_equity = cash + open_holdings_value
        peak = max(peak, open_equity)
        open_gate = _gate(open_equity, peak, month_start_equity, config, monthly_latched)
        if open_gate.monthly_target_reached:
            monthly_latched = True
        if open_gate.overall_drawdown_pct >= config.max_overall_drawdown_pct:
            overall_halted = True
        if overall_halted or monthly_latched:
            for decision in candidates:
                if overall_halted:
                    code = "MAX_OVERALL_DRAWDOWN_REACHED"
                    message = "The overall drawdown halt blocks new entries at this session open."
                else:
                    code = "MONTHLY_PROFIT_TARGET_REACHED"
                    message = "The monthly profit target blocks new entries until next month."
                entry_event(decision, day, "ENTRY_REJECTED", code, message)
            candidates = []
        if candidates:
            allocation = cash / len(candidates)
            fee_rate = config.fee_pct / 100
            slip_rate = config.slippage_pct / 100
            for decision in candidates:
                if allocation <= 0:
                    entry_event(decision, day, "ENTRY_REJECTED", "ZERO_ALLOWED_QUANTITY",
                                "No available cash remains for a whole share.")
                    continue
                row = day_rows.get(decision.ticker)
                if row is None or pd.isna(row.get("atr_14")):
                    entry_event(decision, day, "ENTRY_REJECTED", "ATR_UNAVAILABLE",
                                "The signal session has no ATR14 for sizing.")
                    continue
                raw_open = float(row["open"])
                fill_price = raw_open * (1 + slip_rate)
                affordable_cash = allocation / (1 + fee_rate)
                sizing = size_long_position(
                    current_equity=float(curve[-1]["equity"]) if curve else config.starting_equity,
                    available_cash=affordable_cash,
                    entry_price=fill_price,
                    atr_14=float(factors.loc[
                        (factors["date"] == decision.signal_date)
                        & (factors["ticker"] == decision.ticker), "atr_14"
                    ].iloc[0]),
                    risk_per_trade_pct=config.risk_per_trade_pct,
                )
                quantity = sizing.allowed_quantity
                if not quantity:
                    entry_event(decision, day, "ENTRY_REJECTED",
                                sizing.reason_code, sizing.reason_message)
                    continue
                fee = fill_price * quantity * fee_rate
                slippage_cost = (fill_price - raw_open) * quantity
                entry_costs = fee + slippage_cost
                debit = fill_price * quantity + fee
                if debit > cash:
                    entry_event(decision, day, "ENTRY_REJECTED", "CASH_LIMIT",
                                "The fill plus fees exceeds available cash.")
                    continue
                cash -= debit
                total_costs += entry_costs
                costs_by_ticker[decision.ticker] += entry_costs
                positions[decision.ticker] = {
                    "shares": float(quantity),
                    "stop_price": sizing.stop_price,
                    "signal_date": decision.signal_date,
                    "entry_date": day,
                    "entry_reference_price": raw_open,
                    "entry_costs": entry_costs,
                    "dividends": 0.0,
                }
                entry_event(decision, day, "ENTRY", "ENTRY_EXECUTED",
                            f"Bought {quantity} shares at the next session open.")

        # A new position can reach its stop later in its entry session.
        for ticker in list(positions):
            if positions[ticker]["entry_date"] != day:
                continue
            row = day_rows[ticker]
            stopped = evaluate_long_stop(
                stop_price=positions[ticker]["stop_price"],
                next_open=float(row["open"]),
                next_low=float(row["low"]),
            )
            if stopped.triggered:
                close_position(ticker, stopped.exit_price, day, stopped.reason_code)

        holdings_value = sum(
            position["shares"] * float(day_rows[ticker]["close"])
            for ticker, position in positions.items()
        )
        equity = cash + holdings_value
        peak = max(peak, equity)
        drawdown_pct = (peak - equity) / peak * 100
        entry_gate = _gate(
            equity, peak, month_start_equity, config, monthly_latched
        )
        if entry_gate.monthly_target_reached:
            monthly_latched = True
        if (
            entry_gate.max_overall_drawdown_pct is not None
            and entry_gate.overall_drawdown_pct >= config.max_overall_drawdown_pct
        ):
            overall_halted = True
        if overall_halted or entry_gate.monthly_target_reached:
            codes = list(entry_gate.reason_codes)
            messages = list(entry_gate.reason_messages)
            if overall_halted and "MAX_OVERALL_DRAWDOWN_REACHED" not in codes:
                codes.append("MAX_OVERALL_DRAWDOWN_REACHED")
                messages.append("The overall drawdown halt is active. New entries remain blocked.")
            for code, message in zip(codes, messages):
                _event(events, day, None, "ENTRY_GATE", code, message)

        row = {
            "date": day, "cash": cash, "holdings_value": holdings_value,
            "equity": equity, "peak_equity": peak, "drawdown_pct": drawdown_pct,
            "total_costs": total_costs,
        }
        for ticker in STOCKS:
            position = positions.get(ticker)
            close = float(day_rows[ticker]["close"]) if ticker in day_rows else 0.0
            ticker_equity = config.starting_equity + realized[ticker]
            if position:
                ticker_equity += (
                    position["shares"] * (close - position["entry_reference_price"])
                    + position["dividends"] - position["entry_costs"]
                )
            row[f"equity_{ticker}"] = ticker_equity
            row[f"costs_{ticker}"] = costs_by_ticker[ticker]
        curve.append(row)

        # Decisions use this completed close. Orders are held for tomorrow's open.
        pending_sells = []
        pending_buys = []
        next_month_latch = monthly_latched
        for ticker in STOCKS:
            factor_row = day_rows.get(ticker)
            if factor_row is None:
                continue
            decision = decide(factor_row, holding=ticker in positions)
            record(decision)
            if decision.action == "SELL":
                pending_sells.append(decision)
            elif decision.action == "BUY":
                if overall_halted:
                    entry_event(decision, day, "ENTRY_REJECTED",
                                "MAX_OVERALL_DRAWDOWN_REACHED",
                                "The overall drawdown halt blocks new entries.")
                elif next_month_latch:
                    entry_event(decision, day, "ENTRY_REJECTED",
                                "MONTHLY_PROFIT_TARGET_REACHED",
                                "The monthly profit target blocks new entries until next month.")
                else:
                    pending_buys.append(decision)
            elif decision.action == "STAY_OUT":
                _event(events, day, ticker, "ENTRY_REJECTED",
                       decision.reason_code, decision.reason_message)

    curve_frame = pd.DataFrame(curve)
    trade_frame = pd.DataFrame(trades, columns=TRADE_COLUMNS)
    event_frame = pd.DataFrame(events, columns=EVENT_COLUMNS)
    open_frame = pd.DataFrame([
        {
            "ticker": ticker, "entry_date": p["entry_date"], "shares": p["shares"],
            "stop_price": p["stop_price"], "dividends": p["dividends"],
        }
        for ticker, p in positions.items()
    ], columns=["ticker", "entry_date", "shares", "stop_price", "dividends"])
    metric_values = summarize_performance(
        curve_frame, trade_frame, starting_equity=config.starting_equity,
        monthly_profit_target_pct=config.monthly_profit_target_pct,
        max_overall_drawdown_pct=config.max_overall_drawdown_pct,
        risk_events=event_frame,
    )
    return BacktestSegment(
        "development" if start != 0 or stop < len(session_dates) else "full",
        dates[0], dates[-1], curve_frame, trade_frame, event_frame, open_frame, metric_values,
        decision_log=pd.DataFrame(list(decisions.values()), dtype=object),
    )


def run_backtest(bars: pd.DataFrame, config: BacktestConfig) -> BacktestResult:
    """Run fixed settings on a chronological 80/20 development and final-test split."""
    if "ticker" not in bars or "date" not in bars:
        raise ValueError("bars must contain date and ticker columns")
    ordered = bars.sort_values(["date", "ticker"], ignore_index=True).copy()
    if ordered.empty:
        raise ValueError("bars must contain at least one session")
    if ordered["ticker"].eq(BENCHMARK).sum() == 0:
        raise ValueError("bars must include the ^GSPC benchmark series")
    factors = calculate_factors(ordered, max_atr_pct=config.max_atr_pct)
    session_dates = sorted(pd.Timestamp(value) for value in factors["date"].unique())
    if len(session_dates) < 2:
        raise ValueError("at least two sessions are required for the final-test split")
    split = max(1, floor(len(session_dates) * (1 - FINAL_TEST_FRACTION)))
    split = min(split, len(session_dates) - 1)
    development = _simulate(factors, session_dates, 0, split, config, first_open_signal=False)
    final_test = _simulate(
        factors, session_dates, split, len(session_dates), config, first_open_signal=True
    )
    final_test = replace(final_test, name="final_test")
    benchmark_reference = _benchmark_price_index_reference(
        ordered, (final_test.start_date, final_test.end_date)
    )
    return BacktestResult(
        development=development,
        final_test=final_test,
        final_test_date_range=(final_test.start_date, final_test.end_date),
        benchmark_reference=benchmark_reference,
        config=config,
    )
