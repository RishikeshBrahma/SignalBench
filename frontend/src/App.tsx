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
const shortDate = (value: string) => new Date(value).toLocaleDateString();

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
          ? "Context only; not traded or a cost-adjusted investment simulation."
          : reference.reason_message}
      </small>
    </article>
  );
}

function SegmentResults({ segment, prominent = false, benchmarkReference }: {
  segment: BacktestSegment;
  prominent?: boolean;
  benchmarkReference?: BenchmarkReference;
}) {
  const { portfolio, by_ticker: byTicker } = segment.metrics;
  const events = segment.events ?? [];
  const visibleEvents = events.slice(-40).reverse();

  return (
    <section className={"result-panel " + (prominent ? "result-panel-primary" : "")}>
      <div className="section-heading">
        <div>
          <p className="eyebrow">{prominent ? "Holdout evaluation" : "Rule development window"}</p>
          <h2>{prominent ? "Final test" : "Development"}</h2>
          <p className="muted">{shortDate(segment.start_date)} – {shortDate(segment.end_date)}</p>
        </div>
        {prominent && <span className="badge">Final 20% of sessions</span>}
      </div>
      <div className={"metrics-grid " + (prominent ? "metrics-grid-primary" : "")}>
        <MetricCard
          label={prominent ? "Strategy net profit" : "Net profit"}
          value={currency.format(portfolio.net_profit)}
          note="After reported costs"
        />
        {prominent && benchmarkReference && (
          <BenchmarkReferenceCard reference={benchmarkReference} />
        )}
        <MetricCard label="Win rate" value={percentage(portfolio.win_rate_pct)} />
        <MetricCard label="Largest drawdown" value={percentage(portfolio.largest_drawdown_pct)} />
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
      <DecisionLog entries={segment.decision_log} segment={prominent ? "Final test" : "Development"} />
      <div className="monthly-list portfolio-monthly">
        <h4>Portfolio profit by month</h4>
        <p>
          {Object.keys(portfolio.profit_by_month).length
            ? Object.entries(portfolio.profit_by_month)
                .map(([month, profit]) => month + " " + currency.format(profit))
                .join(" | ")
            : "No monthly observations"}
        </p>
      </div>

      <div className="subsection">
        <div className="section-heading compact-heading">
          <h3>Equity curve</h3>
          <span className="muted">{segment.equity_curve.length.toLocaleString()} sessions</span>
        </div>
        <EquityChart points={segment.equity_curve} label={segment.name + " portfolio"} />
      </div>

      <div className="subsection">
        <h3>Per-stock results</h3>
        {Object.keys(byTicker).length === 0 ? (
          <p className="empty-note">No per-stock metrics were returned.</p>
        ) : (
          <div className="table-scroll">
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
        {Object.keys(byTicker).length > 0 && (
          <div className="monthly-list">
            <h4>Profit by month</h4>
            {Object.entries(byTicker).map(([ticker, metrics]) => (
              <p key={ticker}>
                <strong>{ticker}</strong>{" "}
                {Object.keys(metrics.profit_by_month).length
                  ? Object.entries(metrics.profit_by_month)
                      .map(([month, profit]) => month + " " + currency.format(profit))
                      .join(" · ")
                  : "No monthly observations"}
              </p>
            ))}
          </div>
        )}
      </div>

      <div className="subsection">
        <h3>Trades</h3>
        {segment.trade_ledger.length === 0 ? (
          <p className="empty-note">No trades closed in this segment.</p>
        ) : (
          <div className="table-scroll trade-table">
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
      </div>

      <div className="subsection">
        <h3>Open positions at segment end</h3>
        {segment.open_positions.length === 0 ? (
          <p className="empty-note">No open positions at this segment boundary.</p>
        ) : (
          <>
            <div className="table-scroll">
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
      </div>

      {events.length > 0 && (
        <details className="subsection event-details">
          <summary>Decision and event explanations ({events.length})</summary>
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
        <section className="hero">
          <div>
            <p className="eyebrow">Research workspace</p>
            <h1>Backtest Lab</h1>
            <p className="hero-copy">
              Explore the five-factor rule on historical daily bars. This is a backtest
              and simulation, not a live trading service.
            </p>
          </div>
          <div className="hero-aside">
            <span className="hero-symbols">AAPL <i /> JPM <i /> XOM</span>
            <span className="hero-benchmark">Market reference · ^GSPC</span>
          </div>
        </section>

        <section className="status-panel" aria-labelledby="data-status-title">
          <div className="status-title-row">
            <div>
              <p className="eyebrow">Local API connection</p>
              <h2 id="data-status-title">Data status</h2>
            </div>
            <button className="button button-secondary button-small" onClick={() => void refreshStatus()} disabled={statusLoading}>
              {statusLoading ? "Checking…" : "Refresh status"}
            </button>
          </div>
          <div className="status-grid">
            <div className="status-cell">
              <span className={"status-dot " + (health?.status === "ok" ? "is-online" : "")} />
              <div><strong>FastAPI</strong><span>{statusLoading ? "Checking connection" : health?.status === "ok" ? "Connected" : "Unavailable"}</span></div>
            </div>
            <div className="status-cell">
              <span className={"status-dot " + (summary ? "is-online" : "")} />
              <div>
                <strong>Local dataset</strong>
                <span>{statusLoading ? "Checking dataset" : summary
                  ? summary.row_count.toLocaleString() + " rows · " + shortDate(summary.date_range[0]) + " to " + shortDate(summary.date_range[1])
                  : "Not loaded"}</span>
              </div>
            </div>
            <div className="status-cell status-tickers">
              <span className="status-dot is-info" />
              <div><strong>Benchmark</strong><span>{symbols?.benchmark_symbol ?? "^GSPC"} · reference only</span></div>
            </div>
          </div>
          {statusError && <p className="inline-error" role="status">{statusError}</p>}
        </section>

        <div className="lab-grid">
          <section className="form-panel" aria-labelledby="settings-title">
            <div className="section-heading">
              <div><p className="eyebrow">Run setup</p><h2 id="settings-title">Simulation settings</h2></div>
              <span className="step-number">01</span>
            </div>
            <form onSubmit={submitBacktest}>
              <fieldset className="stock-fieldset">
                <legend>Tradeable stocks</legend>
                <p className="field-help">Select one or more stocks. The benchmark is never tradeable.</p>
                <div className="symbol-options">
                  {(symbols?.tradeable_symbols ?? []).map((symbol) => (
                    <label className={"symbol-option " + (selectedSymbols.includes(symbol) ? "selected" : "")} key={symbol}>
                      <input type="checkbox" checked={selectedSymbols.includes(symbol)} onChange={() => toggleSymbol(symbol)} />
                      <span className="checkbox-box" aria-hidden="true">✓</span><span>{symbol}</span>
                    </label>
                  ))}
                  {!symbols && !statusLoading && <p className="field-help">Stock list unavailable until the API responds.</p>}
                </div>
                <div className="benchmark-lock"><span aria-hidden="true">B</span> {symbols?.benchmark_symbol ?? "^GSPC"} <span>Benchmark only</span></div>
              </fieldset>
              <div className="form-grid">
                <label className="form-field">
                  <span>Starting equity <small>USD</small></span>
                  <input type="number" min="0" step="any" required value={form.starting_equity}
                    onChange={(event) => updateForm("starting_equity", event.target.value)} placeholder="e.g. 10000" />
                </label>
                <label className="form-field">
                  <span>Transaction fee <small>%</small></span>
                  <input type="number" min="0" step="any" required value={form.fee_pct}
                    onChange={(event) => updateForm("fee_pct", event.target.value)} placeholder="Enter fee rate" />
                </label>
                <label className="form-field">
                  <span>Slippage <small>%</small></span>
                  <input type="number" min="0" step="any" required value={form.slippage_pct}
                    onChange={(event) => updateForm("slippage_pct", event.target.value)} placeholder="Enter slippage" />
                  <small className="field-help">Must be less than 100%</small>
                </label>
                <label className="form-field">
                  <span>Monthly profit target <small>%</small></span>
                  <input type="number" min="0" step="any" required value={form.monthly_profit_target_pct}
                    onChange={(event) => updateForm("monthly_profit_target_pct", event.target.value)} placeholder="Enter target" />
                </label>
                <label className="form-field">
                  <span>Maximum drawdown <small>%</small></span>
                  <input type="number" min="0" step="any" required value={form.max_overall_drawdown_pct}
                    onChange={(event) => updateForm("max_overall_drawdown_pct", event.target.value)} placeholder="Enter limit" />
                </label>
                <div className="form-field">
                  <label htmlFor="maximum-atr">Maximum ATR <small>%</small></label>
                  <input id="maximum-atr" type="number" min="0" step="any" required value={form.max_atr_pct}
                    onChange={(event) => updateForm("max_atr_pct", event.target.value)} placeholder="Enter limit" />
                  <a className="field-help" href="#latest-signals">See latest signal preview</a>
                </div>
              </div>
              <p className="form-note">Percentage values use percentage points. For example, enter 0.25 for 0.25%.</p>
              <div className="config-note">
                <span className="config-icon" aria-hidden="true">i</span>
                <span>Backend sizing uses its configured 1% equity risk and 2 × ATR14 stop distance.</span>
              </div>
              {requestError && <p className="form-error" role="alert">{requestError}</p>}
              {!datasetReady && <p className="form-error" role="status">Connect to FastAPI and load the local dataset before running a simulation.</p>}
              <button className="button button-primary run-button" type="submit"
                disabled={running || !datasetReady || !symbols || selectedSymbols.length === 0}>
                <span>{running ? "Running historical simulation…" : "Run backtest"}</span>
                <span aria-hidden="true">{running ? "..." : "->"}</span>
              </button>
              {result && (
                <nav className="decision-links" aria-label="Jump to historical decision logs">
                  <a href="#final-decisions">Final-test decisions</a>
                  <a href="#development-decisions">Development decisions</a>
                </nav>
              )}
              <p className="disclaimer">Historical simulation only. Results are not investment advice or live orders.</p>
            </form>
          </section>

          <aside className="process-panel">
            <p className="eyebrow">How this run works</p>
            <h2>One rule, three stocks</h2>
            <ol className="process-list">
              <li><span>01</span><div><strong>Use completed sessions</strong><p>Signals are calculated after the daily close.</p></div></li>
              <li><span>02</span><div><strong>Simulate next-open execution</strong><p>Entries and exits use the next available session.</p></div></li>
              <li><span>03</span><div><strong>Keep the holdout separate</strong><p>The final 20% is reported as a distinct test window.</p></div></li>
            </ol>
            <div className="benchmark-card">
              <span>Market-direction input</span><strong>{symbols?.benchmark_symbol ?? "^GSPC"}</strong>
              <small>Included for factor calculations only</small>
            </div>
          </aside>
        </div>

        <LatestSignals
          symbols={selectedSymbols}
          atr={form.max_atr_pct}
          ready={datasetReady && !!symbols && !statusLoading}
        />
        {running && (
          <div className="loading-banner" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true" />
            <span>Calculating factors and simulating the development and final-test periods…</span>
          </div>
        )}
        {result && (
          <section className="results-section" aria-labelledby="results-title">
            <div className="results-header">
              <div>
                <p className="eyebrow">Completed historical simulation</p>
                <h2 id="results-title">Backtest results</h2>
                <p className="muted">Selected: {result.selected_symbols.join(", ")} · Final test: {shortDate(result.final_test_date_range[0])} to {shortDate(result.final_test_date_range[1])}</p>
              </div>
              <span className="complete-pill">Run complete</span>
            </div>
            {result.development.trade_ledger.length === 0
              && result.final_test.trade_ledger.length === 0
              && result.development.open_positions.length === 0
              && result.final_test.open_positions.length === 0 && (
                <div className="empty-result" role="status">
                  <strong>No positions were opened in these periods.</strong>
                  <span>The factor history, risk checks, and entry gates may have left every session without an eligible entry.</span>
                </div>
              )}
            <div className="config-summary" aria-label="Backtest configuration">
              <span><strong>Starting equity</strong>{currency.format(result.configuration.starting_equity)}</span>
              <span><strong>Fee</strong>{percentage(result.configuration.fee_pct)}</span>
              <span><strong>Slippage</strong>{percentage(result.configuration.slippage_pct)}</span>
              <span><strong>Monthly target</strong>{percentage(result.configuration.monthly_profit_target_pct)}</span>
              <span><strong>Max drawdown</strong>{percentage(result.configuration.max_overall_drawdown_pct)}</span>
              <span><strong>Max ATR</strong>{percentage(result.configuration.max_atr_pct)}</span>
              <span><strong>Risk per trade</strong>{percentage(result.configuration.risk_per_trade_pct)}</span>
            </div>
            <p className="cost-assumption-note">
              Strategy net profit reflects the fee and slippage settings entered for this run.
              A 0% setting excludes that cost.
            </p>
            <SegmentResults
              segment={result.final_test}
              prominent
              benchmarkReference={result.benchmark_reference}
            />
            <SegmentResults segment={result.development} />
          </section>
        )}
      </div>
      <footer className="footer">
        <span>SignalBench · Historical research</span><span>Not connected to a broker</span>
      </footer>
    </main>
  );
}

export default App;
