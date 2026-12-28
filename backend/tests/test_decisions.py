"""Offline decision checks for synthetic signals and actual factor output."""

import pandas as pd
import pytest

from app.domain.decisions import decide
from app.domain.factors import calculate_factors


def factor_row(score, risk=True):
    return pd.Series({
        "ticker": "JPM",
        "date": pd.Timestamp("2025-01-03"),
        "trend_pass": score >= 1,
        "momentum_pass": score >= 2,
        "market_direction_pass": score >= 3,
        "volume_pass": score >= 4,
        "risk_pass": risk,
    })


@pytest.mark.parametrize("score,action,reason", [
    (0, "STAY_OUT", "ENTRY_SCORE_TOO_LOW"),
    (1, "STAY_OUT", "ENTRY_SCORE_TOO_LOW"),
    (2, "STAY_OUT", "ENTRY_SCORE_TOO_LOW"),
    (3, "BUY", "ENTRY_CONFIRMED"),
    (4, "BUY", "ENTRY_CONFIRMED"),
])
def test_entry_threshold_with_passing_risk(score, action, reason):
    decision = decide(factor_row(score), holding=False)
    assert decision.directional_score == score
    assert decision.risk_pass is True
    assert decision.action == action
    assert decision.reason_code == reason
    assert decision.reason_message


@pytest.mark.parametrize("risk,reason", [
    (False, "RISK_FAILED"),
    (pd.NA, "RISK_UNAVAILABLE"),
])
def test_risk_blocks_entry_without_changing_score(risk, reason):
    decision = decide(factor_row(4, risk), holding=False)
    assert decision.action == "STAY_OUT"
    assert decision.directional_score == 4
    assert decision.risk_pass is (None if risk is pd.NA else False)
    assert decision.reason_code == reason


@pytest.mark.parametrize("risk", [True, False, pd.NA])
@pytest.mark.parametrize("score,action", [
    (0, "SELL"), (1, "SELL"), (2, "HOLD"), (3, "HOLD"), (4, "HOLD"),
])
def test_open_position_depends_on_directional_score_alone(score, action, risk):
    decision = decide(factor_row(score, risk), holding=True)
    assert decision.action == action
    assert decision.directional_score == score
    assert decision.reason_code == ("EXIT_SCORE" if action == "SELL" else "HOLD_SCORE")


@pytest.mark.parametrize("missing", [
    "trend_pass", "momentum_pass", "market_direction_pass", "volume_pass",
])
def test_one_missing_factor_prevents_both_entry_and_score_based_exit(missing):
    strong = factor_row(4)
    weak = factor_row(0)
    strong[missing] = weak[missing] = pd.NA
    entry = decide(strong, holding=False)
    existing = decide(weak, holding=True)
    assert entry.action == "STAY_OUT"
    assert existing.action == "HOLD"
    for decision in (entry, existing):
        assert decision.directional_score is None
        assert decision.factor_statuses[missing] is None
        assert decision.reason_code == "INSUFFICIENT_DATA"
        assert missing.removesuffix("_pass").replace("_", " ") in decision.reason_message


@pytest.mark.parametrize("warmup", [False, True])
def test_stop_loss_overrides_strong_signals_and_warmup(warmup):
    row = factor_row(4)
    if warmup:
        row["momentum_pass"] = row["risk_pass"] = pd.NA
    decision = decide(row, holding=True, stop_loss_triggered=True)
    assert decision.action == "SELL"
    assert decision.directional_score == (None if warmup else 4)
    assert decision.reason_code == "STOP_LOSS_TRIGGERED"


def test_stop_cannot_open_a_short_position():
    assert decide(factor_row(0), holding=False, stop_loss_triggered=True).action == "STAY_OUT"


def test_decisions_use_factor_output_and_preserve_the_completed_session():
    dates = pd.bdate_range("2024-01-02", periods=200)
    stock = pd.DataFrame({
        "date": dates, "ticker": "AAPL", "open": 100, "high": 101, "low": 99,
        "close": 100, "adj_close": range(1, 201), "volume": 100, "is_benchmark": False,
    })
    market = stock.assign(ticker="^GSPC", is_benchmark=True)
    stock.loc[199, "volume"] = 200
    factors = calculate_factors(pd.concat([stock, market]), max_atr_pct=3)
    before = factors.copy(deep=True)

    early = decide(factors.iloc[0], holding=False)
    assert early.action == "STAY_OUT"
    assert early.reason_code == "INSUFFICIENT_DATA"
    assert early.directional_score is None
    assert all(status is None for status in early.factor_statuses.values())
    assert early.risk_pass is None

    latest = decide(factors.iloc[-1], holding=False)
    assert latest.ticker == "AAPL"
    assert latest.signal_date == dates[-1]
    assert latest.action == "BUY"
    assert latest.directional_score == 4
    assert latest.factor_statuses == {
        "trend_pass": True, "momentum_pass": True,
        "market_direction_pass": True, "volume_pass": True,
    }
    assert latest.risk_pass is True
    pd.testing.assert_frame_equal(factors, before)


def test_benchmark_is_never_a_tradable_stock():
    row = factor_row(4)
    row["ticker"] = "^GSPC"
    with pytest.raises(ValueError, match="tradable stock"):
        decide(row, holding=False)


def test_non_boolean_flags_cannot_silently_trigger_trades():
    with pytest.raises(TypeError, match="risk_pass"):
        decide(factor_row(4, "False"), holding=False)
    with pytest.raises(TypeError, match="stop_loss_triggered"):
        decide(factor_row(4), holding=True, stop_loss_triggered="False")
