# SignalBench

SignalBench is a historical simulation for Dumroo Hackathon 2026, Problem 1, **5-Factor Trading Decision System**. It applies one rule to AAPL, JPM, and XOM. The dashboard previews the latest historical signals and explains decisions from simulated trades. The S&P 500 (`^GSPC`) supplies market direction and a comparison return. The strategy never trades it.

## Project layout

```text
data/                 Existing raw and processed CSV files
backend/app/          FastAPI, Python trading engine and CSV repository
backend/tests/        Offline backend tests
frontend/             React and TypeScript dashboard built with Vite
docs/                 System design, data dictionary and evaluation method
```

The combined file is `data/processed/us_daily_ohlcv.csv`. Its schema is documented in [docs/data-dictionary.md](docs/data-dictionary.md). The raw CSVs have additional corporate-action fields that are not in the combined file.

## Run locally (PowerShell)

Start each terminal in the project root. If the dependencies are already installed, skip the setup block.

```powershell
if (-not (Test-Path .\.venv)) { py -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
npm --prefix .\frontend ci
```

In the first terminal, start FastAPI.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --reload
```

Check [API health](http://127.0.0.1:8000/api/v1/health). In the second terminal, start Vite.

```powershell
Set-Location .\frontend
npm run dev
```

Open the URL Vite prints, usually [localhost:5173](http://localhost:5173). Leave `VITE_API_BASE_URL` unset to use the development proxy, which forwards `/api` to `http://127.0.0.1:8000`.

## Test and build

From the project root, run the backend suite and then the frontend production build. The build runs TypeScript checks before Vite bundles the app.

```powershell
.\.venv\Scripts\python.exe -m pytest .\backend\tests -q
Set-Location .\frontend
npm run build
```

## Evaluation and benchmark

The backtester uses the earliest 80% of trading sessions for development and reserves the remaining 20% for the final test. Choose settings on development data and freeze them before reviewing the final test. Each period starts with the configured equity and no positions. Earlier prices can warm up rolling factors. A signal for the first final-test open is evaluated from a fresh account.

**Strategy net profit (USD)** equals ending cash plus the closing value of open positions minus starting equity. Directional signals use adjusted closes. The simulation uses opening or stop prices for execution and the `close` field for valuation. It applies configured fees and slippage and credits positive dividends from the raw files to cash for shares held before the session opens.

**S&P 500 price-index reference (%)** uses `^GSPC` `adj_close` on the exact first and last final-test sessions. The calculation is `((last / first) - 1) * 100`. If either endpoint is unavailable, the dashboard reports that instead of substituting another date. This comparison excludes dividends and trading costs. Its percentage and the strategy's dollar profit use different units.

See [the evaluation method](docs/backtest-validation.md) for execution, risk controls and limitations.

## Data and publishing

The project reads the supplied market data as local CSV input. Do not overwrite these source files as part of application development. Check the source terms and redistribution rights for market data before publishing or redistributing the CSVs. The `.gitignore` intentionally does not ignore `data/`.

See [the system design](docs/system-design.md) for module and API responsibilities.
