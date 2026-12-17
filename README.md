# CBOE EOD Option Chain Collector

Downloads end-of-day option chains from CBOE's free delayed-quotes data and saves **one Excel file per ticker**.
No API key and no account needed.

## Quick start

**Requirement:** Python 3.10+ ([python.org](https://www.python.org/downloads/); on Windows tick *"Add python.exe to PATH"* during install).

```bash
git clone https://github.com/<your-username>/cboe-eod-collector.git
cd cboe-eod-collector
```

| OS | Run |
|---|---|
| Windows | double-click **`run.bat`** |
| macOS / Linux | `./run.sh` |

The first run takes about a minute to set up a private `.venv`. After that it goes straight to downloading.
The output folder opens automatically when the run finishes.

## When to run

Run any time **after 4:15 pm ET** on a trading day. Running in the evening, overnight or at the weekend
fetches the most recent close.
During market hours the script refuses to run, because the data would be intraday. Add `--force` if you really want intraday data.

## Output

```
data/
├── 2026-12-17/                                    <- next trading date
│   ├── SPY_20261216_160000_controllers_chains.xlsx   <- data date (Dec 16 close)
│   ├── QQQ_20261216_160000_controllers_chains.xlsx
│   ├── ...
│   └── _run_summary.json                          <- which tickers succeeded / failed
└── logs/eod_2026-12.log
```

- Each folder is named for the **next trading date**, skipping weekends and NYSE holidays, so Friday's data goes in Monday's folder.
- Columns: `underlying_symbol, underlying_price, contract_symbol, expiration, dte, strike, option_type, open_interest, volume, theoretical_price, last_trade_price, last_trade_time, tick, bid, bid_size, ask, ask_size, open, high, low, prev_close, change, change_percent, implied_volatility, delta, gamma, theta, vega, rho, mid`
- `option_type` is `call` or `put`. `change_percent` is a fraction (0.025 = 2.5%). `mid` = (bid + ask) / 2. `underlying_price` = the 4:00 pm close.
- Non-standard roots such as `B1SPY` are dropped. Index weeklies are kept: SPXW, NDXP, VIXW, RUTW, XSPW.

## Tickers

Edit **`tickers.txt`**, one per line. Lines starting with `#` are ignored. Indexes (SPX, NDX, VIX, RUT, XSP…) are handled automatically.

## Options

```bash
run.bat --tickers SPY QQQ          # only these tickers
run.bat --out "D:\Options Data"    # save somewhere else (or set the CBOE_OUT_DIR environment variable)
run.bat --delay 5                  # slower pacing between tickers (default 3 s)
```
On macOS/Linux use `./run.sh` with the same flags.

Re-running the same day only re-downloads tickers whose file is missing or invalid.

## Being polite to CBOE

CBOE sits behind Cloudflare. The script opens a normal CBOE page first, uses one browser-like session,
waits about 3–4 s between tickers, and retries **only** failed tickers (two passes, with backoff).
About 70 tickers take roughly 5–6 minutes. Home internet works best; cloud servers get blocked more often.

## Schedule it (optional)

**Windows, Task Scheduler:** Create Basic Task → Daily → 4:35 PM → *Start a program* → browse to `run.bat`.
Set *Start in* to the repo folder. Under *Settings*, tick *"Run task as soon as possible after a scheduled start is missed"*.
On non-trading days the script still fetches the last close and skips any files that are already there.

**macOS/Linux, cron** (machine set to ET):
```
35 16 * * 1-5  cd /path/to/cboe-eod-collector && .venv/bin/python cboe_eod.py
```

## Tests

```bash
python -m pytest        # or: python tests/test_layout.py
```
Offline checks of the column layout, call/put labels, change_percent as a fraction, `mid`, root filtering and date rules.

## Credits

Fetch approach based on [jgQuantScripts/CBOE_OPTIONS](https://github.com/jgQuantScripts/CBOE_OPTIONS).
Data © Cboe Global Markets, delayed quotes, for personal use.
