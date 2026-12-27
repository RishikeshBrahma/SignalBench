# SignalBench system design

## Current scaffold

The intended request path is:

```text
React + TypeScript browser app
          -> HTTP/JSON
FastAPI API boundary
          ->
Python domain and backtest engine
          -> read-only access
CSV market-data repository
```

Only the minimal FastAPI health route and frontend shell exist at this stage. The strategy, market-data endpoints, persistence of runs, and backtest are planned work.

## Planned backend responsibilities

| Module | Planned responsibility |
| --- | --- |
| `app/main.py` | Create the FastAPI app and expose the current health endpoint. Later, include versioned API routers. |
| `app/api/v1/` | HTTP routes and request/response coordination. Keep transport concerns out of the domain engine. |
| `app/core/` | Shared settings, logging, and application-level configuration as those needs arise. |
| `app/schemas/` | Typed API request and response models. |
| `app/repositories/csv_market_data.py` | Read and validate the existing processed CSV through a data-access boundary. It should not rewrite source files. |
| `app/domain/data_loader.py` | Prepare validated market data for engine use after repository access. |
| `app/domain/factors.py` | Calculate the five factor observations: trend, momentum, market direction, volume confirmation, and risk. |
| `app/domain/decisions.py` | Apply one configurable rule per stock and produce Buy, Sell, or Stay Out with recorded factor outcomes and reasons. |
| `app/domain/risk.py` | Apply configurable risk limits and planned position constraints. |
| `app/domain/backtest.py` | Simulate decisions and trades over chronological data, including next-session entries and configurable transaction costs. |
| `app/domain/metrics.py` | Summarize backtest performance and risk metrics. |

The rule is shared across AAPL, JPM, and XOM. `^GSPC` is a benchmark input for the market-direction factor, never a traded instrument. Signals use information available through a session close; simulated entry is on the next trading session. This timing must be enforced to avoid look-ahead. Development and final-test periods must be split chronologically. Dates must not be shuffled, and the final holdout must not be used to tune the rule.

Explainability is provided by retaining the factor observations and the reasons for each decision. The initial engine is deterministic and rule-based; it does not add an LLM or machine-learning model.

## Data and persistence path

Initially, `CsvMarketDataRepository` reads the processed CSV under `data/processed/`. The repository boundary keeps file-format concerns out of the domain modules. The CSVs are the supplied input data; application code should treat them as read-only.

There is no database in this scaffold. If user accounts and saved runs are needed later, Supabase Postgres can be evaluated for those application records. That change should add a database-backed repository for user/run records while retaining a clearly defined market-data source. It is not a reason to add SQLAlchemy or database code at this stage.

## Planned API boundary

The API is planned under `/api/v1`. The scaffold currently exposes only `GET /health` for service availability. Later routes may provide read-only market-data summaries, factor/decision previews, and submitted backtest runs with typed schemas. The API should validate inputs, call domain services, and return structured results; it should not contain factor formulas or backtest mechanics.

## Planned deployment shape

At a later stage, the React build can be served as static assets and the FastAPI app can run as a separate application service. The service would receive the processed market-data file through a controlled, read-only artifact or mounted file path. If user accounts and saved runs are introduced, a managed Postgres service could hold those records. This describes a possible shape only; no provider, deployment files, secrets, or infrastructure are configured here.
