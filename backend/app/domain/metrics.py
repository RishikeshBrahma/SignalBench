"""Performance summaries for a backtest equity curve and closed trade ledger."""

from typing import Any

import pandas as pd

from .data_loader import STOCKS


def _monthly_changes(curve: pd.DataFrame, column: str, starting_value: float) -> dict[str, float]:
    if curve.empty:
        return {}
    month_ends = curve.set_index("date")[column].resample("ME").last().dropna()
    values: dict[str, float] = {}
    previous = starting_value
    for date, value in month_ends.items():
        values[date.strftime("%Y-%m")] = float(value - previous)
        previous = float(value)
    return values


def _monthly_target_hit(
    curve: pd.DataFrame, column: str, starting_value: float, target_pct: float
) -> bool:
    if curve.empty:
        return False
    month_ends = curve.set_index("date")[column].resample("ME").last().dropna()
    previous = starting_value
    for value in month_ends:
        if previous > 0 and (float(value) - previous) / previous * 100 >= target_pct:
            return True
        previous = float(value)
    return False


def summarize_performance(
    equity_curve: pd.DataFrame,
    trades: pd.DataFrame,
    *,
    starting_equity: float,
    monthly_profit_target_pct: float,
    max_overall_drawdown_pct: float,
    risk_events: pd.DataFrame,
) -> dict[str, Any]:
    """Return portfolio and per-ticker profit, win, drawdown, cost, and gate summaries."""
    by_ticker: dict[str, dict[str, Any]] = {}
    for ticker in STOCKS:
        equity_column = f"equity_{ticker}"
        cost_column = f"costs_{ticker}"
        values = equity_curve[equity_column] if not equity_curve.empty else pd.Series(dtype=float)
        peak = values.cummax()
        drawdown = (peak - values) / peak * 100 if not values.empty else values
        selected = trades.loc[trades["ticker"] == ticker] if not trades.empty else trades
        net = float(values.iloc[-1] - starting_equity) if not values.empty else 0.0
        by_ticker[ticker] = {
            "net_profit": net,
            "profit_by_month": _monthly_changes(equity_curve, equity_column, starting_equity),
            "win_rate_pct": (
                float(selected["net_pnl"].gt(0).mean() * 100) if not selected.empty else 0.0
            ),
            "largest_drawdown_pct": float(drawdown.max()) if not drawdown.empty else 0.0,
            "total_costs": (
                float(equity_curve[cost_column].iloc[-1]) if not equity_curve.empty else 0.0
            ),
            "monthly_profit_target_reached": _monthly_target_hit(
                equity_curve, equity_column, starting_equity, monthly_profit_target_pct
            ),
            "overall_drawdown_limit_reached": (
                not drawdown.empty and float(drawdown.max()) >= max_overall_drawdown_pct
            ),
        }

    total = float(equity_curve["equity"].iloc[-1]) if not equity_curve.empty else starting_equity
    portfolio_trades = trades
    closed = int(len(portfolio_trades))
    reasons = set(risk_events["reason_code"]) if not risk_events.empty else set()
    final_drawdown = (
        float(equity_curve["drawdown_pct"].max()) if not equity_curve.empty else 0.0
    )
    return {
        "portfolio": {
            "net_profit": total - starting_equity,
            "profit_by_month": _monthly_changes(equity_curve, "equity", starting_equity),
            "win_rate_pct": (
                float(portfolio_trades["net_pnl"].gt(0).mean() * 100)
                if closed else 0.0
            ),
            "largest_drawdown_pct": final_drawdown,
            "total_costs": (
                float(equity_curve["total_costs"].iloc[-1]) if not equity_curve.empty else 0.0
            ),
            "monthly_profit_target_reached": (
                "MONTHLY_PROFIT_TARGET_REACHED" in reasons
                or _monthly_target_hit(
                    equity_curve, "equity", starting_equity, monthly_profit_target_pct
                )
            ),
            "overall_drawdown_limit_reached": (
                "MAX_OVERALL_DRAWDOWN_REACHED" in reasons
                or final_drawdown >= max_overall_drawdown_pct
            ),
            "closed_trades": closed,
        },
        "by_ticker": by_ticker,
    }
