# Market data dictionary

## Combined processed CSV

File: `data/processed/us_daily_ohlcv.csv`

The current combined CSV contains exactly these columns:

| Column | Meaning |
| --- | --- |
| `date` | Trading-session date associated with the daily bar. Dates are New York market dates. |
| `ticker` | Series symbol: `AAPL`, `JPM`, `XOM`, or `^GSPC`. |
| `open` | Provider-reported regular-session opening value for the date. |
| `high` | Provider-reported high value for the date. |
| `low` | Provider-reported low value for the date. |
| `close` | Provider-reported regular-session closing value for the date. |
| `adj_close` | Adjusted closing value supplied by the data source, kept separate from `close`. |
| `volume` | Provider-reported daily volume. For `^GSPC`, this is the provider's benchmark-series volume field. |
| `is_benchmark` | Boolean role flag. It is `true` for `^GSPC` and `false` for AAPL, JPM, and XOM. The benchmark informs market direction and is not traded. |

The combined file does **not** contain `Dividends` or `Stock Splits`. The individual raw CSV files contain those columns (alongside their raw source fields); they have not been included in the combined processed schema.

## Scope and interpretation

The three strategy instruments are AAPL, JPM, and XOM. The `^GSPC` rows are benchmark-only. Raw CSV column names use the source spellings such as `Date`, `Adj Close`, `Dividends`, and `Stock Splits`; the combined file uses normalized names such as `date` and `adj_close`.

The supplied `data/README.md` records the current validation summary and source notes. Check data-provider terms and redistribution rights before publishing or redistributing any market-data files.
