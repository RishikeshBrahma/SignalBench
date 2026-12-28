export type HealthResponse = {
  status: string;
};

export type SymbolsResponse = {
  tradeable_symbols: string[];
  benchmark_symbol: string;
};

export type DataSummaryResponse = {
  row_count: number;
  date_range: [string, string];
  counts_by_ticker: Record<string, number>;
  columns: string[];
  has_dividends: boolean;
  has_stock_splits: boolean;
};

export type BacktestRequest = {
  selected_symbols: string[];
  starting_equity: number;
  fee_pct: number;
  slippage_pct: number;
  monthly_profit_target_pct: number;
  max_overall_drawdown_pct: number;
  max_atr_pct: number;
};

export type BacktestConfig = Omit<BacktestRequest, "selected_symbols"> & {
  risk_per_trade_pct: number;
};

export type SignalPreviewRequest = Pick<BacktestRequest, "selected_symbols" | "max_atr_pct">;

export type Decision = {
  ticker: string;
  signal_date: string;
  action: "BUY" | "STAY_OUT" | "HOLD" | "SELL";
  directional_score: number | null;
  directional_max: number;
  factor_statuses: {
    trend_pass: boolean | null;
    momentum_pass: boolean | null;
    market_direction_pass: boolean | null;
    volume_pass: boolean | null;
  };
  risk_pass: boolean | null;
  reason_code: string;
  reason_message: string;
};

export type SignalPreviewResponse = {
  holding: false;
  next_session_available: boolean;
  signals: (Decision & { action: "BUY" | "STAY_OUT" })[];
};

export type DecisionLogEntry = Decision & {
  first_open_signal: boolean;
  outcome: "ENTERED" | "BLOCKED" | "HELD" | "STAYED_OUT" | "EXITED" |
    "STOP_PREEMPTED" | "NO_NEXT_SESSION";
  outcome_date: string | null;
  outcome_code: string | null;
  outcome_message: string | null;
};

export type PortfolioMetrics = {
  net_profit: number;
  profit_by_month: Record<string, number>;
  win_rate_pct: number;
  largest_drawdown_pct: number;
  total_costs: number;
  monthly_profit_target_reached: boolean;
  overall_drawdown_limit_reached: boolean;
  closed_trades: number;
};

export type TickerMetrics = Omit<PortfolioMetrics, "closed_trades">;

export type BacktestMetrics = {
  portfolio: PortfolioMetrics;
  by_ticker: Record<string, TickerMetrics>;
};

export type TradeRecord = {
  ticker: string;
  signal_date: string;
  entry_date: string;
  entry_price: number;
  exit_date: string;
  exit_price: number;
  shares: number;
  costs: number;
  dividends: number;
  net_pnl: number;
  exit_reason: string;
};

export type EquityPoint = {
  date: string;
  cash: number;
  holdings_value: number;
  equity: number;
  peak_equity: number;
  drawdown_pct: number;
  total_costs: number;
  [tickerEquity: `equity_${string}`]: number;
  [tickerCosts: `costs_${string}`]: number;
};

export type BacktestEvent = {
  date: string;
  ticker: string | null;
  event_type: string;
  reason_code: string;
  reason_message: string;
};

export type OpenPosition = {
  ticker: string;
  entry_date: string;
  shares: number;
  stop_price: number;
  dividends: number;
};

export type BacktestSegment = {
  name: string;
  start_date: string;
  end_date: string;
  metrics: BacktestMetrics;
  trade_ledger: TradeRecord[];
  equity_curve: EquityPoint[];
  events: BacktestEvent[];
  decision_log: DecisionLogEntry[];
  open_positions: OpenPosition[];
};

export type BenchmarkReference = {
  ticker: string;
  label: string;
  available: boolean;
  date_range: [string, string];
  return_pct: number | null;
  reason_code: string | null;
  reason_message: string | null;
};

export type BacktestResponse = {
  selected_symbols: string[];
  configuration: BacktestConfig;
  final_test_date_range: [string, string];
  benchmark_reference: BenchmarkReference;
  development: BacktestSegment;
  final_test: BacktestSegment;
};
