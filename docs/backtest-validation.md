# SignalBench backtest evaluation method

SignalBench evaluates a fixed, rule-based strategy on chronological historical
sessions. Its two windows are called **development** and **final test**, rather
than training and test: the project does not fit a statistical or machine
learning model. The development window is where rule or configuration choices
may be explored. The final-test window is reserved for one evaluation after
those choices have been fixed.

## Chronological split and account reset

The backtester sorts the observed session dates and divides them at the
80-percent point. The earlier sessions form development; the last 20 percent
form final test. Dates remain in order, and rolling factor history is calculated
before the split so the final-test factors can be warmed up.

Each window starts with the configured starting equity and no open positions.
The final-test account does not inherit development cash, positions, pending
orders, drawdown peak, or monthly-target state. If the first final-test open
uses a signal from the preceding close, the decision is recomputed for the
fresh, flat final-test account.

Choose settings using development data and lock them before reviewing the
final-test result. The API returns both windows for one submitted configuration,
but it does not technically prevent a user from submitting another run after
seeing final-test results. For an unbiased evaluation, do not use those results
to revise settings and then report the revised run as the final test.

## Signals, execution, and risk

For each selected tradeable stock, the existing rule evaluates completed
session data:

- Trend passes when adjusted close is above its 50-session average.
- Momentum passes when adjusted close is above its value 20 sessions earlier.
- Market direction passes when the ^GSPC adjusted close is above its 200-session
  average. ^GSPC is used by this factor and is never a tradeable symbol.
- Volume confirmation passes when the stock rose from the prior session and
  volume is above the average of the preceding 20 sessions.
- Risk uses 14-session ATR as a percentage of close and the configured maximum
  ATR percentage.

Trend, momentum, market direction, and volume form the directional score.
Three or four passing directional factors plus a passing risk gate can create a
buy signal when flat. A held position gets a sell signal at a directional score
of zero or one, or when its stop is triggered. Unavailable warm-up factors do
not count as failures and cannot create a buy.

Signals use the completed close and execute at the next available session open.
The backtester uses the configured 1% equity risk per trade and a stop distance
of two times ATR14 unless those risk defaults are changed in code. Monthly
profit targets and maximum overall drawdown settings block new entries;
existing positions continue through their ordinary exit and stop rules.

The report includes portfolio and per-ticker net profit, profit by month, win
rate, largest drawdown, total costs, target/limit status, closed trades, daily
equity curves, events, and open positions. Net profit is based on the window's
equity curve, so open positions are marked to market at the end of a window.
The trade ledger contains closed trades only.

## S&P 500 price-index reference

The final-test reference uses only ^GSPC adjusted_close values on the exact
first and last final-test session dates:

((last adjusted close / first adjusted close) - 1) * 100

The API labels this **S&P 500 price-index reference** and reports those endpoint
dates. If either exact endpoint value is missing or invalid, the reference is
reported as unavailable; the date range is not extended to another session.

This reference is context for comparison. It is not a traded position and does
not include simulated fees or slippage. The added reference is calculated
separately after the strategy simulation and does not feed into strategy profit,
risk gates, trades, or portfolio metrics. ^GSPC remains an input to the
strategy's market-direction factor as described above.

## Fees and slippage

fee_pct and slippage_pct are percentage points. For example, 0.1 means
0.1 percent. Fees and slippage are applied to simulated entries and exits.
Strategy net profit therefore reflects the assumptions submitted for the run.
If either setting is 0, that cost is excluded for that run. Open positions
have incurred entry costs but have no simulated exit costs until they close.
The S&P 500 reference return is not adjusted using these assumptions.

## Limits of the evaluation

The current universe contains only AAPL, JPM, and XOM. The final holdout is a
limited slice of the available history, so its outcome can be sensitive to the
period selected. Historical results and the S&P 500 reference do not establish
future performance or account for every real-world execution condition.
