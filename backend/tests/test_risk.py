"""Offline risk sizing, stop, and entry gate tests."""

import pytest

from app.domain.risk import (
    evaluate_entry_risk_gates,
    evaluate_long_stop,
    size_long_position,
)


def test_one_percent_sizing_example_is_twenty_shares():
    sized = size_long_position(
        current_equity=10_000,
        available_cash=10_000,
        entry_price=100,
        atr_14=2.5,
    )
    assert sized.stop_price == 95
    assert sized.risk_budget == 100
    assert sized.risk_per_share == 5
    assert sized.allowed_quantity == 20
    assert sized.allowed_quantity * sized.risk_per_share <= sized.risk_budget
    assert sized.allowed_quantity * sized.entry_price <= 10_000


def test_cash_limits_size_even_when_risk_budget_allows_more():
    sized = size_long_position(
        current_equity=100_000,
        available_cash=750,
        entry_price=100,
        atr_14=10,
    )
    assert sized.allowed_quantity == 7
    assert sized.reason_code == "SIZED_BY_CASH"
    assert sized.allowed_quantity * sized.entry_price <= 750
    assert sized.allowed_quantity * sized.risk_per_share <= sized.risk_budget


@pytest.mark.parametrize(("field", "value"), [
    ("current_equity", 0),
    ("current_equity", -1),
    ("available_cash", 0),
    ("available_cash", -1),
    ("entry_price", 0),
    ("entry_price", -1),
    ("atr_14", 0),
    ("atr_14", -1),
    ("entry_price", float("inf")),
    ("atr_14", float("nan")),
])
def test_sizing_rejects_invalid_or_nonpositive_inputs(field, value):
    values = dict(current_equity=10_000, available_cash=10_000, entry_price=100, atr_14=2.5)
    values[field] = value
    with pytest.raises(ValueError, match=field):
        size_long_position(**values)


@pytest.mark.parametrize("values", [
    dict(current_equity=100, available_cash=100, entry_price=100, atr_14=1),
    dict(current_equity=10_000, available_cash=99, entry_price=100, atr_14=2.5),
    dict(current_equity=10_000, available_cash=10_000, entry_price=100, atr_14=60),
])
def test_zero_allowed_quantity_has_clear_reason(values):
    if values["entry_price"] <= 2 * values["atr_14"]:
        with pytest.raises(ValueError, match="positive stop_price"):
            size_long_position(**values)
    else:
        sized = size_long_position(**values)
        assert sized.allowed_quantity == 0
        assert sized.reason_code == "ZERO_ALLOWED_QUANTITY"
        assert "No whole share" in sized.reason_message


def test_stop_is_untouched():
    stop = evaluate_long_stop(stop_price=95, next_open=101, next_low=96)
    assert not stop.triggered
    assert stop.exit_price is None
    assert stop.reason_code == "STOP_NOT_REACHED"


def test_stop_uses_stop_price_when_session_low_reaches_it():
    stop = evaluate_long_stop(stop_price=95, next_open=101, next_low=95)
    assert stop.triggered
    assert stop.exit_price == 95
    assert stop.reason_code == "STOP_REACHED_INTRADAY"


def test_gap_below_stop_uses_open_and_warns_of_larger_loss():
    stop = evaluate_long_stop(stop_price=95, next_open=90, next_low=88)
    assert stop.triggered
    assert stop.exit_price == 90
    assert stop.reason_code == "STOP_GAP_OPEN"
    assert "exceed planned risk" in stop.reason_message


@pytest.mark.parametrize(("stop", "opening", "low"), [
    (0, 100, 99),
    (95, 0, 90),
    (95, 100, 0),
    (95, 90, 91),
])
def test_stop_rejects_invalid_prices_or_ohlc(stop, opening, low):
    with pytest.raises(ValueError):
        evaluate_long_stop(stop_price=stop, next_open=opening, next_low=low)


def gate(*, current, peak=10_000, month_start=10_000, max_dd=20, target=5, latched=False):
    return evaluate_entry_risk_gates(
        current_equity=current,
        equity_peak=peak,
        month_start_equity=month_start,
        max_overall_drawdown_pct=max_dd,
        monthly_profit_target_pct=target,
        monthly_target_already_reached=latched,
    )


def test_overall_drawdown_from_peak_blocks_at_exact_limit():
    result = gate(current=8_000)
    assert result.overall_drawdown_pct == 20
    assert not result.entries_allowed
    assert result.reason_codes == ("MAX_OVERALL_DRAWDOWN_REACHED",)


def test_overall_drawdown_below_limit_allows_entries():
    result = gate(current=8_001, month_start=8_001, target=None)
    assert result.overall_drawdown_pct == pytest.approx(19.99)
    assert result.entries_allowed
    assert result.reason_codes == ()


def test_monthly_profit_target_blocks_at_exact_limit():
    result = gate(current=10_500, peak=10_500)
    assert result.monthly_profit_pct == 5
    assert result.monthly_target_reached
    assert not result.entries_allowed
    assert result.reason_codes == ("MONTHLY_PROFIT_TARGET_REACHED",)


def test_monthly_target_latches_until_caller_resets_for_next_month():
    result = gate(current=10_100, peak=10_100, latched=True)
    assert result.monthly_profit_pct == 1
    assert result.monthly_target_reached
    assert not result.entries_allowed
    next_month = gate(current=10_100, peak=10_100, month_start=10_100, latched=False)
    assert not next_month.monthly_target_reached
    assert next_month.entries_allowed


def test_both_gates_report_reasons_and_limits_can_be_explicitly_disabled():
    result = gate(current=8_000, month_start=7_500, target=5)
    assert not result.entries_allowed
    assert result.reason_codes == (
        "MAX_OVERALL_DRAWDOWN_REACHED",
        "MONTHLY_PROFIT_TARGET_REACHED",
    )
    disabled = gate(current=8_000, max_dd=None, target=None)
    assert disabled.entries_allowed
    assert disabled.max_overall_drawdown_pct is None
    assert disabled.monthly_profit_target_pct is None


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf")])
def test_risk_gate_limits_must_be_valid_percentage_points(value):
    with pytest.raises(ValueError):
        gate(current=10_000, max_dd=value)
    with pytest.raises(ValueError):
        gate(current=10_000, target=value)


def test_monthly_target_has_no_artificial_upper_limit():
    result = gate(current=25_000, peak=25_000, target=150)
    assert result.monthly_profit_pct == 150
    assert result.monthly_target_reached
    assert not result.entries_allowed


def test_risk_gates_reject_equity_peak_below_current_equity():
    with pytest.raises(ValueError, match="equity_peak"):
        gate(current=10_001)
