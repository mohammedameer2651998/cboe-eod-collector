"""Offline checks of the transform (no network). Run: python -m pytest  (or: python tests/test_layout.py)"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cboe_eod as c  # noqa: E402

RAW = {"data": {"close": 680.12, "options": [
    {"option": "SPY261218C00680000", "bid": 3.1, "ask": 3.2, "percent_change": 2.5, "theo": 3.15,
     "iv": 0.14, "last_trade_time": "2026-12-16T15:59:58", "prev_day_close": 2.75},
    {"option": "SPY261218P00680000", "bid": 2.9, "ask": 3.0, "percent_change": -3.3},
    {"option": "B1SPY261218C00680000", "bid": 1, "ask": 2},
]}}


def test_layout_and_rules():
    df = c.transform(RAW, "SPY", date(2026, 12, 16))
    assert list(df.columns) == c.COLUMNS and c.COLUMNS[-1] == "mid"
    assert len(df) == 2                                   # B1SPY dropped
    assert set(df.option_type) == {"call", "put"}
    assert df.change_percent.round(6).tolist() == [0.025, -0.033]  # stored as fraction
    assert df.mid.round(6).tolist() == [3.15, 2.95]
    assert (df.underlying_price == 680.12).all()
    assert df.strike.iloc[0] == 680.0 and df.dte.iloc[0] == 2


def test_dates():
    assert c.next_trading_day(date(2026, 12, 16)) == date(2026, 12, 17)
    assert c.next_trading_day(date(2026, 12, 18)) == date(2026, 12, 21)  # Fri -> Mon
    assert c.next_trading_day(date(2026, 12, 24)) == date(2026, 12, 28)  # Christmas
    assert c.file_name("SPY", date(2026, 11, 16)) == "SPY_20261116_160000_controllers_chains.xlsx"


if __name__ == "__main__":
    test_layout_and_rules(); test_dates(); print("all tests passed")
