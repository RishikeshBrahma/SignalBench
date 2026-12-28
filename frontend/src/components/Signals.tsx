import { useEffect, useState } from "react";
import { signalBenchApi } from "../api/client";
import type { Decision, DecisionLogEntry, SignalPreviewResponse } from "../types/api";

const actions = { BUY: "BUY", STAY_OUT: "STAY OUT", HOLD: "HOLD", SELL: "SELL" };
const outcomes = {
  ENTERED: "Position opened",
  BLOCKED: "Entry blocked",
  HELD: "Position held",
  STAYED_OUT: "Stayed out",
  EXITED: "Position closed",
  STOP_PREEMPTED: "Stop took priority over SELL",
  NO_NEXT_SESSION: "No next open in this period",
};
const pageSize = 6;

function ActionBadge({ action }: { action: Decision["action"] }) {
  return <span className={"action-badge action-" + action}>{actions[action]}</span>;
}

function Score({ decision }: { decision: Decision }) {
  return (
    <span className="signal-score">
      {decision.directional_score === null
        ? "Score unavailable"
        : <>Score <strong>{decision.directional_score} / {decision.directional_max}</strong></>}
    </span>
  );
}

function Factor({ label, status }: { label: string; status: boolean | null }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={status === null ? "unknown" : status ? "pass" : "fail"}>
        {status === null ? "Unavailable" : status ? "Pass" : "Fail"}
      </dd>
    </div>
  );
}

function Factors({ decision }: { decision: Decision }) {
  const flags = decision.factor_statuses;
  return (
    <dl className="factor-list">
      <Factor label="Trend" status={flags.trend_pass} />
      <Factor label="Momentum" status={flags.momentum_pass} />
      <Factor label="Market direction" status={flags.market_direction_pass} />
      <Factor label="Volume confirmation" status={flags.volume_pass} />
      <Factor label="ATR risk" status={decision.risk_pass} />
    </dl>
  );
}

function PreviewCards({ symbols, limit }: { symbols: string[]; limit: number }) {
  const [preview, setPreview] = useState<SignalPreviewResponse | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const data = await signalBenchApi.getLatestSignals(
          { selected_symbols: symbols, max_atr_pct: limit }, controller.signal,
        );
        if (!controller.signal.aborted) setPreview(data);
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Unable to load the preview.");
        }
      }
    }, 350);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [symbols, limit, attempt]);

  if (error) return (
    <div className="inline-error" role="alert">
      {error}{" "}
      <button type="button" className="button button-secondary button-small"
        onClick={() => { setError(""); setAttempt(attempt + 1); }}>Retry preview</button>
    </div>
  );
  if (!preview) return <p className="empty-note" role="status">Checking historical signals…</p>;
  if (!preview.signals.length) return <p className="empty-note">No historical signals available.</p>;
  return (
    <>
      <div className="signal-cards">
        {preview.signals.map((signal) => (
          <article key={signal.ticker} className="signal-card">
            <header>
              <h3>{signal.ticker}</h3>
              <ActionBadge action={signal.action} />
            </header>
            <div className="signal-meta">
              <time>{signal.signal_date.slice(0, 10)}</time>
              <Score decision={signal} />
            </div>
            <Factors decision={signal} />
            <p>{signal.reason_message}</p>
          </article>
        ))}
      </div>
      {!preview.next_session_available && (
        <p className="signal-footnote">
          No next-session bar is available. Execution would fall outside the available history.
        </p>
      )}
    </>
  );
}

export function LatestSignals({ symbols, atr, ready }: {
  symbols: string[];
  atr: string;
  ready: boolean;
}) {
  const limit = Number(atr);
  const valid = atr.trim() !== "" && Number.isFinite(limit) && limit >= 0;
  return (
    <section className="result-panel signal-preview" id="latest-signals" aria-labelledby="preview-title">
      <header className="section-heading">
        <div>
          <p className="eyebrow">Historical simulation · Latest available data</p>
          <h2 id="preview-title">Latest signal preview</h2>
        </div>
        {valid && <span className="badge">Max ATR {limit}%</span>}
      </header>
      <p className="signal-intro">
        Each stock starts with no position. The score counts four directional factors.
        ATR risk is a separate entry check. A BUY is a rule signal, not an executed trade.
      </p>
      {!ready ? <p className="empty-note">The preview needs a loaded dataset and stock list.</p>
        : !symbols.length ? <p className="empty-note">Select a stock above to see its signal.</p>
        : !valid ? (
          <p className="empty-note">
            Enter a nonnegative <a href="#maximum-atr">Maximum ATR (%)</a> above.
            The preview updates automatically without running a backtest.
          </p>
        ) : <PreviewCards key={symbols.join(",") + "/" + limit} symbols={symbols} limit={limit} />}
    </section>
  );
}

function LogRow({ row }: { row: DecisionLogEntry }) {
  return (
    <li className="decision-row">
      <div className="decision-identity">
        <strong>{row.ticker}</strong>
        <time>{row.signal_date.slice(0, 10)}</time>
        <ActionBadge action={row.action} />
        <Score decision={row} />
        {row.first_open_signal && <small>Prior close for first open</small>}
      </div>
      <Factors decision={row} />
      <div className="decision-reason">
        <p>{row.reason_message}</p>
        <strong className={row.outcome === "BLOCKED" ? "blocked" : ""}>
          {outcomes[row.outcome]}
        </strong>
        {row.outcome_date && row.outcome_date !== row.signal_date && (
          <time> · {row.outcome_date.slice(0, 10)}</time>
        )}
        {row.outcome_message && <p>{row.outcome_message}</p>}
      </div>
    </li>
  );
}

export function DecisionLog({ entries, segment }: { entries: DecisionLogEntry[]; segment: string }) {
  const [ticker, setTicker] = useState("");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(0);
  const symbols = [...new Set(entries.map((entry) => entry.ticker))].sort();
  const selected = entries.filter((entry) => !ticker || entry.ticker === ticker);
  const filtered = selected.filter((entry) => !action || entry.action === action).reverse();
  const start = page * pageSize;
  const visible = filtered.slice(start, start + pageSize);
  const end = start + visible.length;

  return (
    <section className="decision-log" aria-label={segment + " decision log"}
      id={segment === "Final test" ? "final-decisions" : "development-decisions"}>
      <div className="log-heading">
        <h3>Historical decision log · {segment}</h3>
        <label>Ticker
          <select value={ticker} onChange={(e) => { setTicker(e.target.value); setPage(0); }}>
            <option value="">All stocks</option>
            {symbols.map((symbol) => <option key={symbol}>{symbol}</option>)}
          </select>
        </label>
      </div>
      <div className="action-filters" role="group" aria-label="Filter by rule action">
        {Object.entries({ "": "All", ...actions }).map(([key, label]) => (
          <button key={key} type="button" aria-pressed={key === action}
            onClick={() => { setAction(key); setPage(0); }}>
            {label} <span>{key ? selected.filter((row) => row.action === key).length : selected.length}</span>
          </button>
        ))}
      </div>
      <p className="muted">
        Newest signals first. The rule uses the position at each close. Outcomes show what the simulation did.
      </p>
      {visible.length ? (
        <>
          <ul className="decision-rows">
            {visible.map((row) => <LogRow key={row.ticker + row.signal_date} row={row} />)}
          </ul>
          <div className="log-pages">
            <span role="status">{start + 1}–{end} of {filtered.length}</span>
            <button className="button button-secondary button-small" type="button"
              disabled={!page} onClick={() => setPage(page - 1)}>Newer</button>
            <button className="button button-secondary button-small" type="button"
              disabled={end === filtered.length} onClick={() => setPage(page + 1)}>Older</button>
          </div>
        </>
      ) : <p className="empty-note" role="status">No decisions match these filters.</p>}
    </section>
  );
}
