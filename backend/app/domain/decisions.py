"""Deterministic long-only decisions for one completed stock session."""

from dataclasses import dataclass
from typing import Literal

import pandas as pd
from pandas.api.types import is_bool

from .data_loader import STOCKS

Action = Literal["BUY", "STAY_OUT", "HOLD", "SELL"]
DIRECTIONAL_FACTORS = ("trend_pass", "momentum_pass", "market_direction_pass", "volume_pass")


@dataclass(frozen=True)
class Decision:
    """None denotes an unavailable flag or an incomplete directional score."""

    ticker: str
    signal_date: pd.Timestamp
    action: Action
    directional_score: int | None
    factor_statuses: dict[str, bool | None]
    risk_pass: bool | None
    reason_code: str
    reason_message: str


def _boolean(value: object, name: str) -> bool:
    """Accept Python and pandas boolean scalars without coercing strings or numbers."""
    if not is_bool(value):
        raise TypeError(f"{name} must be a boolean")
    return bool(value)


def _status(row: pd.Series, name: str) -> bool | None:
    value = row[name]
    return None if pd.isna(value) else _boolean(value, name)


def decide(
    row: pd.Series, *, holding: bool, stop_loss_triggered: bool = False
) -> Decision:
    """Evaluate one calculate_factors row using the position at the session close.

    A stop can only close an existing position. Risk gates entries only.
    The signal date is the input session. Execution is outside this rule.
    """
    ticker = row["ticker"]
    if ticker not in STOCKS:
        raise ValueError(f"Expected a tradable stock, got {ticker!r}")
    signal_date = pd.Timestamp(row["date"])
    if pd.isna(signal_date):
        raise ValueError("A signal date is required")
    holding = _boolean(holding, "holding")
    stop_loss_triggered = _boolean(stop_loss_triggered, "stop_loss_triggered")

    statuses = {name: _status(row, name) for name in DIRECTIONAL_FACTORS}
    risk = _status(row, "risk_pass")
    missing = [name for name, value in statuses.items() if value is None]
    score = None if missing else sum(value is True for value in statuses.values())

    def result(action: Action, code: str, message: str) -> Decision:
        return Decision(
            ticker=ticker,
            signal_date=signal_date,
            action=action,
            directional_score=score,
            factor_statuses=statuses,
            risk_pass=risk,
            reason_code=code,
            reason_message=message,
        )

    if holding and stop_loss_triggered:
        return result("SELL", "STOP_LOSS_TRIGGERED", "The stop loss was triggered. Close the position.")

    if score is None:
        names = ", ".join(name.removesuffix("_pass").replace("_", " ") for name in missing)
        return result(
            "HOLD" if holding else "STAY_OUT",
            "INSUFFICIENT_DATA",
            f"The directional score is incomplete. Waiting for data on {names}.",
        )

    summary = f"{score} of 4 directional factors passed."
    if holding:
        if score <= 1:
            return result("SELL", "EXIT_SCORE", f"{summary} A score of 0 or 1 closes the position.")
        return result("HOLD", "HOLD_SCORE", f"{summary} The score is above the exit threshold of 1.")

    if risk is None:
        return result("STAY_OUT", "RISK_UNAVAILABLE", f"{summary} The entry risk check is unavailable.")
    if not risk:
        return result("STAY_OUT", "RISK_FAILED", f"{summary} The entry risk check failed.")
    if score < 3:
        return result("STAY_OUT", "ENTRY_SCORE_TOO_LOW", f"{summary} Entry requires at least 3.")
    return result("BUY", "ENTRY_CONFIRMED", f"{summary} The entry risk check passed.")
