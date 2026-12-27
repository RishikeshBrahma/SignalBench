"""Read local daily market data without modifying the supplied CSVs."""

import csv
from pathlib import Path

import pandas as pd

from ..domain.data_loader import (
    ACTIONS,
    SYMBOLS,
    MarketDataError,
    validate_actions,
    validate_market_data,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _read_csv(path: Path, symbol: str) -> pd.DataFrame:
    """Read text first so a malformed row cannot silently shift the CSV columns."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file, strict=True)
            header = [name.strip().lower().replace(" ", "_") for name in next(reader, [])]
            if not header or "" in header or len(header) != len(set(header)):
                raise MarketDataError(f"{path} [{symbol}]: missing or duplicate column names")
            rows = []
            for row in reader:
                if len(row) != len(header):
                    raise MarketDataError(
                        f"{path} row {reader.line_num} [{symbol}]: "
                        f"expected {len(header)} fields, got {len(row)}"
                    )
                rows.append(row)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise MarketDataError(f"{path} [{symbol}]: cannot read CSV: {exc}") from exc
    return pd.DataFrame(rows, columns=header)


class CsvMarketDataRepository:
    """Resolve relative paths from the project root, independent of the working directory.

    By default, look for raw/ alongside processed/. A standalone combined
    file uses raw/ in its own directory. Missing raw files supply no actions.
    """

    def __init__(
        self,
        processed_path: str | Path = "data/processed/us_daily_ohlcv.csv",
        raw_dir: str | Path | None = None,
    ) -> None:
        self.processed_path = PROJECT_ROOT / processed_path
        folder = self.processed_path.parent
        data_dir = folder.parent if folder.name == "processed" else folder
        self.raw_dir = PROJECT_ROOT / raw_dir if raw_dir is not None else data_dir / "raw"

    def load(self) -> pd.DataFrame:
        """Return validated daily bars and any available actions, keyed by ticker and date."""
        data = _read_csv(self.processed_path, ", ".join(SYMBOLS))
        bars = validate_market_data(data, self.processed_path)
        actions = []
        for ticker in SYMBOLS:
            path = self.raw_dir / f"{ticker}.csv"
            if not path.exists():
                continue
            raw = _read_csv(path, ticker)
            if any(name in raw for name in ACTIONS):
                actions.append(validate_actions(raw, ticker, path))

        if not actions:
            return bars
        return bars.merge(
            pd.concat(actions, ignore_index=True),
            how="left",
            on=["ticker", "date"],
            validate="one_to_one",
        )
