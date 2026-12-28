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

const factorLabels = {
  trend_pass: "Trend",
  momentum_pass: "Momentum",
  market_direction_pass: "Market direction",
  volume_pass: "Volume confirmation",
};
const factorKeys = Object.keys(factorLabels) as (keyof Decision["factor_statuses"])[];

function Score({ decision }: { decision: Decision }) {
  return (
    <span className="signal-score">
      {decision.directional_score === null
        ? "Score unavailable"
        : <>Score <strong>{decision.directional_score} / {decision.directional_max}</strong></>}
    </span>
  );
}

// Translate the engine's reason. Only the API chooses the action and score.
function explanation(signal: Decision) {
  const names = (status: boolean | null) => new Intl.ListFormat("en").format(
    factorKeys.filter((key) => signal.factor_statuses[key] === status)
      .map((key) => factorLabels[key].toLowerCase())
  );
  const score = `${signal.directional_score} of ${signal.directional_max}`;
  switch (signal.reason_code) {
    case "ENTRY_CONFIRMED":
      return `${score} checks passed and ATR is within the limit, so the rule signals a buy at the next open.`;
    case "ENTRY_SCORE_TOO_LOW":
      return `Only ${score} checks passed because ${names(false)} failed. A buy needs at least 3.`;
    case "RISK_FAILED":
      return "ATR exceeded the volatility limit, so the risk check blocked entry.";
    case "RISK_UNAVAILABLE":
      return "There is no ATR reading to check against your limit, so the rule cannot buy.";
    case "INSUFFICIENT_DATA":
      return `The score needs more data for ${names(null)}. ${signal.action === "HOLD"
        ? "The existing position stays open." : "The rule waits before buying."}`;
    case "HOLD_SCORE":
      return `${score} checks passed. The score is high enough to keep the position open.`;
    case "EXIT_SCORE":
      return `${score} checks passed. The rule signals an exit at the next open.`;
    case "STOP_LOSS_TRIGGERED":
      return "The price reached the stop, triggering an exit.";
    default:
      return signal.reason_message;
  }
}

function Factor({ label, status }: { label: string; status: boolean | null }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={status === null ? "unknown" : status ? "pass" : "fail"}>
        <span aria-hidden="true">{status === null ? "–" : status ? "✓" : "×"}</span>
        {status === null ? "Unavailable" : status ? "Pass" : "Fail"}
      </dd>
    </div>
  );
}

function Factors({ decision }: { decision: Decision }) {
  return (
    <div className="checks">
      <dl className="factor-list" aria-label="Directional checks">
        {factorKeys.map((key) => (
          <Factor key={key} label={factorLabels[key]} status={decision.factor_statuses[key]} />
        ))}
      </dl>
      <dl className="factor-list risk-check" aria-label="Separate entry check">
        <Factor label="ATR risk (separate)" status={decision.risk_pass} />
      </dl>
    </div>
  );
}

function RuleHelp() {
  return (
    <details className="rule-help">
      <summary>How this rule works</summary>
      <div className="rule-columns">
        <div>
          <h3>What the five checks mean</h3>
          <p><strong>Trend</strong> passes when the adjusted close is above its 50-session average.</p>
          <p><strong>Momentum</strong> passes when the adjusted close is higher than 20 sessions ago.</p>
          <p><strong>Market direction</strong> passes when the S&amp;P 500 adjusted close is above its 200-session average.</p>
          <p><strong>Volume confirmation</strong> needs a rise in adjusted close and more volume than the average of the previous 20 sessions.</p>
          <p><strong>ATR risk</strong> compares 14-session average true range, a measure of price movement, with the closing price. It passes when that percentage is at or below Maximum ATR.</p>
        </div>
        <div>
          <h3>What each signal means</h3>
          <p><strong>BUY</strong> signals an entry at the next session open when you hold no shares, at least 3 of 4 checks pass and ATR risk passes. Account limits can still block the entry.</p>
          <p><strong>STAY OUT</strong> means no entry. Fewer than 3 checks passed, ATR risk failed, or required data was unavailable.</p>
          <p><strong>HOLD</strong> keeps a simulated position open at a score of 2 to 4 if no stop triggers. An incomplete score also keeps it open unless stopped.</p>
          <p><strong>SELL</strong> signals an exit at the next open for a score of 0 or 1. A stop can close a position independently, even before a scheduled sale.</p>
          <p>Unavailable means the data is incomplete. The ATR check adds no points and cannot trigger a sale by itself.</p>
        </div>
      </div>
    </details>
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
      <div className="signal-cards" aria-live="polite">
        {preview.signals.map((signal) => (
          <article key={signal.ticker} className="signal-card">
            <header>
              <h3>{signal.ticker}</h3>
              <ActionBadge action={signal.action} />
            </header>
            <time dateTime={signal.signal_date.slice(0, 10)}>{signal.signal_date.slice(0, 10)}</time>
            <p className="signal-why">{explanation(signal)}</p>
            <div className="signal-meta">
              <span>Directional checks</span>
              <Score decision={signal} />
            </div>
            <Factors decision={signal} />
          </article>
        ))}
      </div>
      {!preview.next_session_available && (
        <p className="signal-footnote">
          The dataset ends before the next session opens, so any BUY would fall outside the available history.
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
      <header className="step-heading">
        <span className="step-number" aria-hidden="true">2</span>
        <h2 id="preview-title">Latest signal preview</h2>
      </header>
      <p className="signal-intro">
        This preview uses the latest available historical close and assumes you hold no shares.
        It uses no live quotes and places no orders. HOLD and SELL require an open position in the backtest.
      </p>
      <RuleHelp />
      {!ready ? <p className="empty-note">The preview needs a loaded dataset and stock list.</p>
        : !symbols.length ? <p className="empty-note">Select a stock above to see its signal.</p>
        : !valid ? (
          <p className="empty-note">
            Enter zero or more for <a href="#maximum-atr">Maximum ATR (%)</a>. Signals update automatically.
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
        <p>{explanation(row)}</p>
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
    <section className="decision-log" aria-label={segment + " decision log"}>
      <div className="log-heading">
        <h3>{segment} signals</h3>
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
        Newest signals first. HOLD and SELL require an existing simulated position.
        A BUY can still be blocked by the account limits. Stops are recorded in the trade ledger and event log.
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
