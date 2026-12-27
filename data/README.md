# Dumroo Hackathon 2026 - US daily market data

**Validated.** 6,008 combined rows. All CSVs passed read-back checks.

Run time in UTC - 2026-12-27T15:58:27+00:00

Requested range - 2021-01-01 through the latest completed US session. The bundled NYSE calendar expects 1,502 sessions per symbol from 2021-01-04 through 2026-12-24.

| Symbol | Role | Rows received | First date | Last date | Missing values by field | Session gaps | Validation |
| --- | --- | ---: | --- | --- | --- | ---: | --- |
| AAPL | Stock | 1502 | 2021-01-04 | 2026-12-24 | none | 0 | PASS |
| JPM | Stock | 1502 | 2021-01-04 | 2026-12-24 | none | 0 | PASS |
| XOM | Stock | 1502 | 2021-01-04 | 2026-12-24 | none | 0 | PASS |
| ^GSPC | Benchmark only | 1502 | 2021-01-04 | 2026-12-24 | none | 0 | PASS |

A dash means the check could not run. Counts refer to this attempt.

## Reproduce from the project root in PowerShell

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements-data.txt
.\.venv\Scripts\python.exe .\fetch_us_daily.py --tickers 'AAPL' 'JPM' 'XOM' '^GSPC' --start 2021-01-01 --output-dir 'data'
~~~

Both dates are inclusive. Omit --end to refresh through the latest completed
session. To repeat a successful window, set --end to its last session date.
The script makes at most three history calls per symbol, waiting 2 and 4
seconds for temporary failures. It stops on persistent errors. A failed
download or validation leaves any previous CSVs in place.

Run the offline tests with `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v`.
They use temporary sample data and do not establish live market coverage.

## Source and files

Yahoo Finance via [yfinance](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html),
daily regular hours. The request disables automatic and backward adjustment,
repair and rounding. The script converts the inclusive end to an exclusive
provider boundary. Dates are New York trading dates.

- **raw/SYMBOL.csv** retains all columns returned by yfinance, including
  Adj Close, Dividends, Stock Splits and Capital Gains when available.
- **processed/us_daily_ohlcv.csv** contains date, ticker, open, high, low,
  close, adj_close, volume and is_benchmark, sorted by date then ticker.
  Only ^GSPC has is_benchmark=true. The index is a reference only.
- Close and Adj Close stay separate. A missing Adj Close is reported and
  left blank. No prices are imputed. The script never derives OHLC from
  adjusted prices.

## Checks and limitations

Each symbol must contain every completed [XNYS session](https://pypi.org/project/exchange-calendars/)
in the requested range, covering at least two full years. Weekends, exchange
holidays and open sessions are excluded. Early closes count after the scheduled
close. Unexpected dates, unparseable or unsorted dates, duplicate keys, missing
OHLCV, nonfinite values, nonpositive prices, negative volume and a high or low
that fails to contain both open and close block publication. Adjusted prices
are checked when present. The script reads back and compares all CSVs before
publishing. Blank optional fields are reported separately.

Raw means the history returned by yfinance. Yahoo may revise history or
reflect splits. [yfinance can expose missing volume as zero](https://github.com/ranaroussi/yfinance/blob/main/yfinance/scrapers/history.py)
and [can return Close as Adj Close](https://github.com/ranaroussi/yfinance/blob/main/yfinance/utils.py)
when no separate series is supplied. These upstream cases may be indistinguishable
in the returned data. A delayed bar or a calendar discrepancy can cause a gap.
Review any such dates before rerunning. This selected group of companies does
not represent the entire US stock market.

The bundled calendar covers 2021–2028 when exchange-calendars is unavailable.
Its sources are the NYSE notices for
[2021](https://ir.theice.com/press/news-details/2020/NYSE-Group-Announces-2021-2022-and-2023-Holiday-and-Early-Closings-Calendar/default.aspx),
[2022–24](https://ir.theice.com/press/news-details/2021/NYSE-Group-Announces-2022-2023-and-2024-Holiday-and-Early-Closings-Calendar/default.aspx),
[2025](https://ir.theice.com/press/news-details/2023/NYSE-Group-Announces-2024-2025-and-2026-Holiday-and-Early-Closings-Calendar/default.aspx),
[January 9, 2025](https://ir.theice.com/press/news-details/2024/The-New-York-Stock-Exchange-Will-Close-Markets-on-January-9-to-Honor-the-Passing-of-Former-President-Jimmy-Carter-on-National-Day-of-Mourning/default.aspx)
and [2026–28](https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/default.aspx).
Future unscheduled closures may require a calendar update.
