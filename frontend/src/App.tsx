import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { EquityChart } from "./components/EquityChart";
import { DecisionLog, LatestSignals } from "./components/Signals";
import { signalBenchApi } from "./api/client";
import type {
  BenchmarkReference,
  BacktestRequest,
  BacktestResponse,
  BacktestSegment,
  DataSummaryResponse,
  HealthResponse,
  SymbolsResponse,
} from "./types/api";

type FormState = {
  starting_equity: string;
  fee_pct: string;
  slippage_pct: string;
  monthly_profit_target_pct: string;
  max_overall_drawdown_pct: string;
  max_atr_pct: string;
};

const emptyForm: FormState = {
  starting_equity: "",
  fee_pct: "",
  slippage_pct: "",
  monthly_profit_target_pct: "",
  max_overall_drawdown_pct: "",
  max_atr_pct: "",
};

const currency = new Intl.NumberFormat(undefined, {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 2,
});

const percentage = (value: number) => value.toFixed(2) + "%";
const shortDate = (value: string) => value.slice(0, 10);

const settings = [
  { field: "starting_equity", label: "Starting equity (USD)", placeholder: "e.g. 10000",
    hint: "Starting cash for each period." },
  { field: "fee_pct", label: "Transaction fee (%)", placeholder: "Enter fee rate",
    hint: "Fee charged on each purchase and sale." },
  { field: "slippage_pct", label: "Slippage (%)", placeholder: "Enter slippage",
    hint: "Extra price cost per trade. Must be below 100%." },
  { field: "monthly_profit_target_pct", label: "Monthly profit target (%)", placeholder: "Enter target",
    hint: "Hitting this gain pauses new entries until next month." },
  { field: "max_overall_drawdown_pct", label: "Maximum drawdown (%)", placeholder: "Enter limit",
    hint: "A drop this large from peak equity stops new entries for the rest of the period." },
] as const;

function MetricCard({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <article className="metric-card">
      <span>{label}</span>
      <strong>{value}</strong>
      {note && <small>{note}</small>}
    </article>
  );
}

function BenchmarkReferenceCard({ reference }: { reference: BenchmarkReference }) {
  return (
    <article className="metric-card benchmark-metric">
      <span>{reference.label}</span>
      <strong>{reference.available && reference.return_pct !== null
        ? percentage(reference.return_pct)
        : "Unavailable"}</strong>
      <small>{shortDate(reference.date_range[0])} - {shortDate(reference.date_range[1])}</small>
      <small>
        {reference.available
          ? "For comparison only. This price-index return excludes dividends and trading costs. The strategy credits recorded cash dividends on shares held before the session opens."
          : reference.reason_message}
      </small>
    </article>
  );
}

function SegmentResults({ segment, prominent = false, benchmarkReference, symbols }: {
  symbols: string[];
  segment: BacktestSegment;
  prominent?: boolean;
  benchmarkReference?: BenchmarkReference;
}) {
  const { portfolio, by_ticker: byTicker } = segment.metrics;
  const events = segment.events ?? [];
  const [eventLimit, setEventLimit] = useState(40);
  const visibleEvents = events.slice(-eventLimit).reverse();
  const tickers = Object.keys(byTicker);
  const months = Object.keys(portfolio.profit_by_month);

  return (
    <section className={prominent ? "result-panel result-panel-primary" : "development-body"}>
      <div className="section-heading">
        <div>
          <h2>{prominent ? "Final-test summary" : "Development summary"}</h2>
          <p className="muted">{symbols.join(", ")} · {shortDate(segment.start_date)} to {shortDate(segment.end_date)}</p>
        </div>
        {prominent && <span className="badge">Final 20% of sessions</span>}
      </div>
      <div className={"metrics-grid " + (prominent ? "metrics-grid-primary" : "")}>
        <MetricCard
          label={prominent ? "Strategy net profit" : "Net profit"}
          value={currency.format(portfolio.net_profit)}
          note="Includes open positions at closing prices"
        />
        {prominent && benchmarkReference && (
          <BenchmarkReferenceCard reference={benchmarkReference} />
        )}
        <MetricCard label="Win rate" value={percentage(portfolio.win_rate_pct)} />
        <MetricCard label="Maximum drawdown" value={percentage(portfolio.largest_drawdown_pct)} />
        <MetricCard label="Total costs" value={currency.format(portfolio.total_costs)} />
      </div>
      <div className="gate-row" aria-label="Risk gate results">
        <span className={portfolio.monthly_profit_target_reached ? "gate-hit" : "gate-clear"}>
          Monthly target {portfolio.monthly_profit_target_reached ? "reached" : "not reached"}
        </span>
        <span className={portfolio.overall_drawdown_limit_reached ? "gate-hit" : "gate-clear"}>
          Overall drawdown limit {portfolio.overall_drawdown_limit_reached ? "reached" : "not reached"}
        </span>
        <span>{portfolio.closed_trades} closed trades</span>
      </div>
      <p className="muted cost-note">
        Net profit reflects your fees and slippage. A 0% setting excludes that cost.
      </p>
      {!segment.trade_ledger.length && !segment.open_positions.length && (
        <p className="empty-note" role="status">No positions opened in this period. Check the decision log for the reasons.</p>
      )}
      <details className="subsection">
        <summary>Historical decision log ({segment.decision_log.length.toLocaleString()})</summary>
        <DecisionLog entries={segment.decision_log} segment={prominent ? "Final test" : "Development"} />
      </details>
      <details className="subsection">
        <summary>Equity curve ({segment.equity_curve.length.toLocaleString()} sessions)</summary>
        <EquityChart points={segment.equity_curve} label={segment.name + " portfolio"} />
      </details>
      <details className="subsection">
        <summary>Monthly profit by portfolio and stock</summary>
        {months.length === 0 ? <p className="empty-note">No monthly observations.</p> : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Monthly profit">
            <table>
              <thead><tr>
                <th scope="col">Month</th><th scope="col">Portfolio</th>
                {tickers.map((ticker) => <th scope="col" key={ticker}>{ticker}</th>)}
              </tr></thead>
              <tbody>
                {months.map((month) => (
                  <tr key={month}>
                    <th scope="row">{month}</th>
                    <td>{currency.format(portfolio.profit_by_month[month])}</td>
                    {tickers.map((ticker) => {
                      const profit = byTicker[ticker].profit_by_month[month];
                      return <td key={ticker}>{profit == null ? "Unavailable" : currency.format(profit)}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
      <details className="subsection">
        <summary>Per-stock results</summary>
        {tickers.length === 0 ? (
          <p className="empty-note">No per-stock metrics were returned.</p>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Per-stock results">
            <table>
              <thead><tr>
                <th scope="col">Stock</th><th scope="col">Net profit</th>
                <th scope="col">Win rate</th><th scope="col">Max drawdown</th><th scope="col">Costs</th>
              </tr></thead>
              <tbody>
                {Object.entries(byTicker).map(([ticker, metrics]) => (
                  <tr key={ticker}>
                    <th scope="row">{ticker}</th>
                    <td>{currency.format(metrics.net_profit)}</td>
                    <td>{percentage(metrics.win_rate_pct)}</td>
                    <td>{percentage(metrics.largest_drawdown_pct)}</td>
                    <td>{currency.format(metrics.total_costs)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>

      <details className="subsection">
        <summary>Trade ledger ({segment.trade_ledger.length})</summary>
        {segment.trade_ledger.length === 0 ? (
          <p className="empty-note">No trades closed in this segment.</p>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Trade ledger">
            <table>
              <thead><tr>
                <th scope="col">Stock</th><th scope="col">Signal</th><th scope="col">Entry</th>
                <th scope="col">Exit</th><th scope="col">Shares</th><th scope="col">Net P/L</th>
                <th scope="col">Reason</th>
              </tr></thead>
              <tbody>
                {segment.trade_ledger.map((trade, index) => (
                  <tr key={trade.ticker + "-" + trade.entry_date + "-" + index}>
                    <th scope="row">{trade.ticker}</th>
                    <td>{shortDate(trade.signal_date)}</td>
                    <td>{shortDate(trade.entry_date)} · {currency.format(trade.entry_price)}</td>
                    <td>{shortDate(trade.exit_date)} · {currency.format(trade.exit_price)}</td>
                    <td>{trade.shares}</td><td>{currency.format(trade.net_pnl)}</td>
                    <td>{trade.exit_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>

      <details className="subsection">
        <summary>Open positions at period end ({segment.open_positions.length})</summary>
        {segment.open_positions.length === 0 ? (
          <p className="empty-note">No open positions at this segment boundary.</p>
        ) : (
          <>
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Open positions">
              <table>
                <thead><tr>
                  <th scope="col">Stock</th><th scope="col">Entry date</th>
                  <th scope="col">Shares</th><th scope="col">Stop price</th><th scope="col">Dividends</th>
                </tr></thead>
                <tbody>
                  {segment.open_positions.map((position) => (
                    <tr key={position.ticker}>
                      <th scope="row">{position.ticker}</th>
                      <td>{shortDate(position.entry_date)}</td><td>{position.shares}</td>
                      <td>{currency.format(position.stop_price)}</td><td>{currency.format(position.dividends)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted">These positions are marked to market and were not force-closed at the segment boundary.</p>
          </>
        )}
      </details>

      {events.length > 0 && (
        <details className="subsection event-details">
          <summary>Event log ({events.length})</summary>
          {events.length > visibleEvents.length && (
            <p className="muted">Showing the latest {visibleEvents.length} events.</p>
          )}
          <ul className="event-list">
            {visibleEvents.map((event, index) => (
              <li key={event.date + "-" + (event.ticker ?? "portfolio") + "-" + event.reason_code + "-" + index}>
                <span className="event-meta">
                  {shortDate(event.date)} · {event.ticker ?? "Portfolio"} · {event.event_type} · {event.reason_code}
                </span>
                <span>{event.reason_message}</span>
              </li>
            ))}
          </ul>
          {events.length > visibleEvents.length && (
            <button className="button button-small button-secondary" type="button"
              onClick={() => setEventLimit(eventLimit + 40)}>Show older events</button>
          )}
        </details>
      )}
    </section>
  );
}

function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [summary, setSummary] = useState<DataSummaryResponse | null>(null);
  const [symbols, setSymbols] = useState<SymbolsResponse | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [selectedSymbols, setSelectedSymbols] = useState<string[]>([]);
  const [form, setForm] = useState<FormState>(emptyForm);
  const [result, setResult] = useState<BacktestResponse | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const inFlightRef = useRef(false);

  const refreshStatus = useCallback(async () => {
    setStatusLoading(true);
    setStatusError(null);
    const [healthResult, summaryResult, symbolsResult] = await Promise.allSettled([
      signalBenchApi.getHealth(),
      signalBenchApi.getDataSummary(),
      signalBenchApi.getSymbols(),
    ]);
    if (healthResult.status === "fulfilled") setHealth(healthResult.value);
    else setHealth(null);
    if (summaryResult.status === "fulfilled") setSummary(summaryResult.value);
    else setSummary(null);
    if (symbolsResult.status === "fulfilled") {
      setSymbols(symbolsResult.value);
      setSelectedSymbols((current) =>
        current.length > 0
          ? current.filter((symbol) => symbolsResult.value.tradeable_symbols.includes(symbol))
          : symbolsResult.value.tradeable_symbols,
      );
    } else {
      setSymbols(null);
    }
    const errors = [healthResult, summaryResult, symbolsResult]
      .filter((item): item is PromiseRejectedResult => item.status === "rejected")
      .map((item) => item.reason instanceof Error ? item.reason.message : "API request failed.");
    if (errors.length) setStatusError(errors.join(" "));
    setStatusLoading(false);
  }, []);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  function updateForm(key: keyof FormState, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  function toggleSymbol(symbol: string) {
    setSelectedSymbols((current) =>
      current.includes(symbol)
        ? current.filter((item) => item !== symbol)
        : [...current, symbol],
    );
  }

  async function submitBacktest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlightRef.current) return;
    setRequestError(null);
    setResult(null);
    if (selectedSymbols.length === 0) {
      setRequestError("Select at least one tradeable stock.");
      return;
    }
    const values = Object.fromEntries(
      Object.entries(form).map(([key, value]) => [key, Number(value)]),
    ) as Record<keyof FormState, number>;
    if (Object.values(form).some((value) => value.trim() === "")) {
      setRequestError("Enter a value for every backtest setting.");
      return;
    }
    if (Object.values(values).some((value) => !Number.isFinite(value))) {
      setRequestError("Every setting must be a finite number.");
      return;
    }
    if (values.starting_equity <= 0) {
      setRequestError("Starting equity must be greater than zero.");
      return;
    }
    if (values.slippage_pct < 0 || values.slippage_pct >= 100) {
      setRequestError("Slippage must be at least 0 and less than 100 percentage points.");
      return;
    }
    if (
      values.fee_pct < 0 || values.monthly_profit_target_pct < 0
      || values.max_overall_drawdown_pct < 0 || values.max_atr_pct < 0
    ) {
      setRequestError("Fees, targets, and limits must be zero or greater.");
      return;
    }
    const request: BacktestRequest = {
      selected_symbols: selectedSymbols,
      ...values,
    };
    inFlightRef.current = true;
    setRunning(true);
    try {
      setResult(await signalBenchApi.runBacktest(request));
    } catch (error) {
      setRequestError(error instanceof Error ? error.message : "The backtest request failed.");
    } finally {
      inFlightRef.current = false;
      setRunning(false);
    }
  }

  const datasetReady = Boolean(health?.status === "ok" && summary);

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#top" aria-label="SignalBench home">
          <span className="brand-mark" aria-hidden="true">S</span>
          <span>SignalBench</span>
        </a>
        <span className="mode-tag">Historical simulation</span>
      </header>
      <div className="page-content" id="top">
        <header className="hero">
          <h1>Backtest Lab</h1>
          <p>See why a stock gets a signal, then try the same rule on past trading sessions.</p>
        </header>

        <section className="data-strip" aria-label="Historical data status">
          <span className={"status-dot " + (datasetReady ? "is-online" : "")} aria-hidden="true" />
          <span role="status">
            {statusLoading ? "Checking historical data…" : (
              <>
                {health?.status === "ok" ? "Historical data service connected" : "Data service unavailable"}
                {summary
                  ? <> · {summary.row_count.toLocaleString()} rows · {shortDate(summary.date_range[0])} to {shortDate(summary.date_range[1])}</>
                  : " · Local data unavailable"}
              </>
            )}
          </span>
          <button className="button button-secondary button-small" type="button"
            onClick={() => void refreshStatus()} disabled={statusLoading}>Refresh</button>
        </section>
        {statusError && <p className="inline-error" role="alert">{statusError}</p>}

        <section className="form-panel" aria-labelledby="selection-title">
          <header className="step-heading">
            <span className="step-number" aria-hidden="true">1</span>
            <h2 id="selection-title">Choose stocks and set Maximum ATR</h2>
          </header>
          <div className="selection-grid">
            <fieldset className="stock-fieldset">
              <legend>Stocks to check</legend>
              <div className="symbol-options">
                {symbols?.tradeable_symbols.map((symbol) => (
                  <label className={"symbol-option " + (selectedSymbols.includes(symbol) ? "selected" : "")} key={symbol}>
                    <input type="checkbox" checked={selectedSymbols.includes(symbol)} onChange={() => toggleSymbol(symbol)} />
                    {symbol}
                  </label>
                ))}
                {!symbols && <span className="muted">{statusLoading ? "Loading stocks…" : "Stocks unavailable"}</span>}
              </div>
              <p className="field-help">S&amp;P 500 ({symbols?.benchmark_symbol ?? "^GSPC"}) is a benchmark only.</p>
            </fieldset>
            <div className="form-field">
              <label htmlFor="maximum-atr">Maximum ATR (%)</label>
              <input id="maximum-atr" form="backtest-form" type="number" min="0" step="any" required
                aria-describedby="atr-help" value={form.max_atr_pct}
                onChange={(event) => updateForm("max_atr_pct", event.target.value)} placeholder="Enter a volatility limit" />
              <p className="field-help" id="atr-help">The largest average price range you allow for a new entry, as a percentage of the closing price.</p>
            </div>
          </div>
        </section>

        <LatestSignals
          symbols={selectedSymbols}
          atr={form.max_atr_pct}
          ready={datasetReady && !!symbols && !statusLoading}
        />

        <section className="form-panel" aria-labelledby="settings-title">
          <header className="step-heading">
            <span className="step-number" aria-hidden="true">3</span>
            <h2 id="settings-title">Backtest settings</h2>
          </header>
          <p className="signal-intro">Use the stocks and ATR limit above. Enter percentages directly, such as 0.25 for 0.25%.</p>
          <form id="backtest-form" onSubmit={submitBacktest}>
            <div className="form-grid">
              {settings.map(({ field, label, hint, placeholder }) => (
                <div key={field} className="form-field">
                  <label htmlFor={field}>{label}</label>
                  <input id={field} type="number" min="0" step="any" required value={form[field]}
                    onChange={(event) => updateForm(field, event.target.value)}
                    aria-describedby={field + "-hint"} placeholder={placeholder} />
                  <p className="field-help" id={field + "-hint"}>{hint}</p>
                </div>
              ))}
            </div>
            {requestError && <p className="form-error" role="alert">{requestError}</p>}
            <div className="run-row">
              <p>Planned risk is capped at 1% of equity per trade. The stop is 2 × ATR below entry. Price gaps can increase losses.</p>
              <button className="button run-button" type="submit"
                disabled={running || !datasetReady || !symbols || selectedSymbols.length === 0}>
                {running ? "Running simulation…" : "Run backtest"}
              </button>
            </div>
          </form>
        </section>

        <div role="status">
          {running && <p className="loading-banner">Simulating the development and final-test periods…</p>}
          {result && <a className="result-link" href="#results">Backtest complete · View final-test summary</a>}
        </div>
        {result && (
          <section className="results-section" id="results" aria-label="Backtest results" tabIndex={-1}>
            <SegmentResults segment={result.final_test} prominent benchmarkReference={result.benchmark_reference}
              symbols={result.selected_symbols} />
            <details className="result-panel run-settings">
              <summary>Settings used for this run</summary>
              <div className="config-summary">
                <span><strong>Starting equity</strong>{currency.format(result.configuration.starting_equity)}</span>
                <span><strong>Fee</strong>{result.configuration.fee_pct}%</span>
                <span><strong>Slippage</strong>{result.configuration.slippage_pct}%</span>
                <span><strong>Monthly target</strong>{result.configuration.monthly_profit_target_pct}%</span>
                <span><strong>Max drawdown</strong>{result.configuration.max_overall_drawdown_pct}%</span>
                <span><strong>Max ATR</strong>{result.configuration.max_atr_pct}%</span>
                <span><strong>Risk per trade</strong>{result.configuration.risk_per_trade_pct}%</span>
              </div>
            </details>
            <details className="result-panel development">
              <summary>Development results · Earlier 80% of sessions</summary>
              <SegmentResults segment={result.development} symbols={result.selected_symbols} />
            </details>
          </section>
        )}
      </div>
      <footer className="footer">
        <span>SignalBench · Historical simulation only</span><span>No live trading or broker connection</span>
      </footer>
    </main>
  );
}

export default App;
