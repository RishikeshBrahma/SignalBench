# SignalBench

SignalBench is a hackathon project scaffold for Dumroo Hackathon 2026, Problem 1: **5-Factor Trading Decision System**. It is planned to apply one configurable, explainable rule to AAPL, JPM, and XOM. The S&P 500 series (`^GSPC`) is a market-direction benchmark only and is not traded by the strategy.

The project currently contains the market data and a minimal React/FastAPI scaffold. Factor calculations, trading decisions, position sizing, backtesting, and data APIs have not been implemented.

## Project layout

```text
data/                 Existing raw and processed CSV files
backend/app/          FastAPI entry point and planned Python engine modules
backend/tests/        Backend test location
frontend/             Minimal Vite, React, and TypeScript app
docs/                 System design and CSV data dictionary
```

The combined file is `data/processed/us_daily_ohlcv.csv`. Its schema is documented in [docs/data-dictionary.md](docs/data-dictionary.md). The raw CSVs have additional corporate-action fields that are not in the combined file.

## Backend setup (PowerShell)

From the project root, activate the existing virtual environment and install the scaffold dependencies when you are ready:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\backend\requirements.txt
Set-Location .\backend
uvicorn app.main:app --reload
```

The health endpoint is available at `http://127.0.0.1:8000/health`. For a fresh checkout without an existing `.venv`, create one with `py -3.12 -m venv .venv` before activating it.

## Frontend setup

In a second terminal from the project root:

```powershell
Set-Location .\frontend
npm install
npm run dev
```

Vite prints the local URL, normally `http://localhost:5173`.

## Data and publishing

The project reads the supplied market data as local CSV input. Do not overwrite these source files as part of application development. Check the source terms and redistribution rights for market data before publishing or redistributing the CSVs. The `.gitignore` intentionally does not ignore `data/`.

See [docs/system-design.md](docs/system-design.md) for planned module and API responsibilities. `.env.example` is a starting reference only; the scaffold does not yet load these variables.
