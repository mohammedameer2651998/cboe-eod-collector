r"""
CBOE EOD option-chain collector (fetch logic based on jgQuantScripts/CBOE_OPTIONS).

  python cboe_eod.py                       # latest EOD, all tickers in tickers.txt
  python cboe_eod.py --tickers SPY QQQ     # just a few
  python cboe_eod.py --out "D:\\Options"   # save somewhere else (or set CBOE_OUT_DIR)
  python cboe_eod.py --open                # open the output folder when done

Output: <out>/<NEXT_TRADING_DATE>/<TICKER>_<DATADATE>_160000_controllers_chains.xlsx
"""
import argparse
import json
import os
import logging
import random
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

ET = ZoneInfo("America/New_York")
HERE = Path(__file__).resolve().parent
DEFAULT_OUT = Path(os.environ.get("CBOE_OUT_DIR", HERE / "data"))

# Indexes are served under a leading underscore on CBOE's CDN.
INDEXES = {"SPX", "NDX", "VIX", "RUT", "XSP", "DJX", "OEX", "XEO", "MRUT", "NANOS"}
# Main roots to keep per ticker (anything else, e.g. B1SPY, is dropped).
EXTRA_ROOTS = {"SPX": {"SPXW"}, "NDX": {"NDXP"}, "VIX": {"VIXW"}, "RUT": {"RUTW"}, "XSP": {"XSPW"}}

# Column layout of the reference file (SPY_..._controllers_chains / QQQ_20261113) + mid.
COLUMNS = [
    "underlying_symbol", "underlying_price", "contract_symbol", "expiration", "dte",
    "strike", "option_type", "open_interest", "volume", "theoretical_price",
    "last_trade_price", "last_trade_time", "tick", "bid", "bid_size", "ask", "ask_size",
    "open", "high", "low", "prev_close", "change", "change_percent",
    "implied_volatility", "delta", "gamma", "theta", "vega", "rho", "mid",
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
OCC = re.compile(r"^(?P<root>[A-Z0-9]+?)(?P<ymd>\d{6})(?P<cp>[CP])(?P<strike>\d{8})$")

# ---------------------------------------------------------------- calendar
FALLBACK_HOLIDAYS = {  # NYSE full closures, used only if pandas_market_calendars is missing
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}


def trading_days(start: date, end: date) -> list[date]:
    try:
        import pandas_market_calendars as mcal
        sched = mcal.get_calendar("NYSE").schedule(start_date=start, end_date=end)
        return [d.date() for d in sched.index]
    except Exception:
        out, d = [], start
        while d <= end:
            if d.weekday() < 5 and d.isoformat() not in FALLBACK_HOLIDAYS:
                out.append(d)
            d += timedelta(days=1)
        return out


def is_trading_day(d: date) -> bool:
    return d in trading_days(d, d)


def next_trading_day(d: date) -> date:
    return trading_days(d + timedelta(days=1), d + timedelta(days=10))[0]


def data_date(now: datetime) -> date:
    """Today if it's a trading day and past 16:00 ET, else the previous trading day."""
    d = now.date()
    if is_trading_day(d) and (now.hour, now.minute) >= (9, 30):
        return d
    return trading_days(d - timedelta(days=10), d - timedelta(days=1))[-1]

# ---------------------------------------------------------------- fetch
def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.cboe.com/",
        "Origin": "https://www.cboe.com",
    })
    try:  # warm up with a normal page so the session looks like a browser
        s.get("https://www.cboe.com/delayed_quotes/spy/quote_table",
              headers={"Accept": "text/html,application/xhtml+xml"}, timeout=30)
    except requests.RequestException as e:
        logging.warning("Warm-up page failed (%s); continuing", e)
    return s


def fetch_raw(s: requests.Session, ticker: str) -> dict:
    sym = f"_{ticker}" if ticker in INDEXES else ticker
    url = f"https://cdn.cboe.com/api/global/delayed_quotes/options/{sym}.json"
    r = s.get(url, timeout=60)
    r.raise_for_status()
    return r.json()

# ---------------------------------------------------------------- transform
def transform(raw: dict, ticker: str, ddate: date) -> pd.DataFrame:
    d = raw["data"]
    und = d.get("close") or d.get("current_price")
    df = pd.DataFrame(d["options"])
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)

    parts = df["option"].str.extract(OCC)
    keep = {ticker} | EXTRA_ROOTS.get(ticker, set())
    mask = parts["root"].isin(keep)
    df, parts = df[mask].copy(), parts[mask]

    exp = pd.to_datetime(parts["ymd"], format="%y%m%d")
    g = lambda c: pd.to_numeric(df[c], errors="coerce") if c in df else pd.NA
    out = pd.DataFrame({
        "underlying_symbol": ticker,
        "underlying_price": und,
        "contract_symbol": df["option"].values,
        "expiration": exp.values,
        "dte": (exp - pd.Timestamp(ddate)).dt.days.values,
        "strike": (parts["strike"].astype(int) / 1000).values,
        "option_type": parts["cp"].map({"C": "call", "P": "put"}).values,
        "open_interest": g("open_interest"),
        "volume": g("volume"),
        "theoretical_price": g("theo"),
        "last_trade_price": g("last_trade_price"),
        "last_trade_time": pd.to_datetime(df.get("last_trade_time"), errors="coerce"),
        "tick": df.get("tick"),
        "bid": g("bid"), "bid_size": g("bid_size"),
        "ask": g("ask"), "ask_size": g("ask_size"),
        "open": g("open"), "high": g("high"), "low": g("low"),
        "prev_close": g("prev_day_close"),
        "change": g("change"),
        "change_percent": g("percent_change") / 100.0,   # 2.5 -> 0.025
        "implied_volatility": g("iv"),
        "delta": g("delta"), "gamma": g("gamma"), "theta": g("theta"),
        "vega": g("vega"), "rho": g("rho"),
    })
    out["mid"] = (out["bid"] + out["ask"]) / 2
    if hasattr(out["last_trade_time"].dtype, "tz") and out["last_trade_time"].dt.tz is not None:
        out["last_trade_time"] = out["last_trade_time"].dt.tz_localize(None)
    out = out.sort_values(["expiration", "strike", "option_type"], kind="stable")
    return out.reset_index(drop=True)[COLUMNS]

# ---------------------------------------------------------------- validate / save
def file_name(ticker: str, ddate: date) -> str:
    return f"{ticker}_{ddate:%Y%m%d}_160000_controllers_chains.xlsx"


def validate(path: Path) -> str | None:
    if not path.exists():
        return "missing"
    try:
        df = pd.read_excel(path, index_col=0)
    except Exception as e:
        return f"unreadable ({e})"
    if list(df.columns) != COLUMNS:
        return "column mismatch"
    if len(df) == 0:
        return "no rows"
    if df["underlying_price"].isna().all():
        return "no underlying price"
    return None


def run_one(s, ticker, ddate, folder) -> str | None:
    path = folder / file_name(ticker, ddate)
    try:
        df = transform(fetch_raw(s, ticker), ticker, ddate)
        df.to_excel(path, sheet_name="Sheet1")
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    err = validate(path)
    if not err:
        logging.info("%-6s %6d contracts -> %s", ticker, len(df), path.name)
    return err


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--tickers-file", default=str(HERE / "tickers.txt"))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--delay", type=float, default=3.0)
    ap.add_argument("--force", action="store_true", help="allow running during market hours (intraday data)")
    ap.add_argument("--open", action="store_true", help="open the output folder when finished")
    args = ap.parse_args()

    out_root = Path(args.out)
    (out_root / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(out_root / "logs" / f"eod_{datetime.now(ET):%Y-%m}.log",
                                                      encoding="utf-8"),
                                  logging.StreamHandler(sys.stdout)])

    now = datetime.now(ET)
    in_session = is_trading_day(now.date()) and (9, 30) <= (now.hour, now.minute) < (16, 15)
    if in_session and not args.force:
        logging.warning("Market is open (%s ET); CBOE data would be intraday, not EOD. "
                        "Run after 4:15 pm ET, or add --force.", now.strftime("%H:%M"))
        return 2

    tickers = args.tickers or [t.strip().upper() for t in Path(args.tickers_file).read_text().splitlines()
                               if t.strip() and not t.startswith("#")]
    ddate = data_date(now)
    folder = out_root / next_trading_day(ddate).isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    logging.info("Data date %s -> folder %s (%d tickers)", ddate, folder, len(tickers))

    s = make_session()
    failed = {}
    for i, t in enumerate(tickers):
        if validate(folder / file_name(t, ddate)) is None:
            logging.info("%-6s already valid, skipping", t)
            continue
        err = run_one(s, t, ddate, folder)
        if err:
            failed[t] = err
            logging.warning("%-6s failed: %s", t, err)
        time.sleep(args.delay + random.uniform(0, 1))

    for attempt in (1, 2):  # retry pass: only the failures, with backoff
        if not failed:
            break
        wait = 30 * attempt
        logging.info("Retry pass %d for %s in %ds", attempt, ", ".join(failed), wait)
        time.sleep(wait)
        s = make_session()
        for t in list(failed):
            err = run_one(s, t, ddate, folder)
            if err:
                failed[t] = err
            else:
                failed.pop(t)
            time.sleep(args.delay * 2)

    summary = {"data_date": str(ddate), "folder": str(folder),
               "ok": [t for t in tickers if t not in failed], "failed": failed}
    (folder / "_run_summary.json").write_text(json.dumps(summary, indent=2))
    if args.open:
        open_folder(folder)
    if failed:
        logging.error("FAILED: %s", failed)
        return 1
    logging.info("All %d tickers saved in %s", len(tickers), folder)
    return 0


def open_folder(folder: Path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)  # noqa
        elif sys.platform == "darwin":
            os.system(f'open "{folder}"')
        else:
            os.system(f'xdg-open "{folder}" >/dev/null 2>&1')
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
