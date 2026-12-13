"""Collect 30-minute intraday bars for DFM + ADX tickers from TradingView's public scanner.

The scanner only returns the *current* 30-min bar, so this runs every ~10 minutes during
market hours; each run overwrites the current bar, so the last capture of a bar wins.
Output: uae-stocks/intraday_30m.csv (last KEEP_DAYS trading days, Dubai local time).
"""
import csv, json, os, urllib.request
from datetime import datetime, timezone, timedelta

from fetch_prices import DFM_TICKERS, ADX_TICKERS, TV_ALIAS, UA

KEEP_DAYS = 10
DUBAI = timezone(timedelta(hours=4))
OUT = os.path.join(os.environ.get("DATA_DIR") or os.path.dirname(os.path.abspath(__file__)), "intraday_30m.csv")
FIELDS = ["ticker", "market", "bar_time", "date", "open", "high", "low", "close", "volume",
          "day_open", "prev_close"]


def scan():
    cands = {}
    for mkt, tickers in (("DFM", DFM_TICKERS), ("ADX", ADX_TICKERS)):
        for t in tickers:
            for c in TV_ALIAS.get(t, [t]):
                cands[f"{mkt}:{c}"] = (t, mkt)
    body = {"symbols": {"tickers": list(cands)},
            "columns": ["time|30", "open|30", "high|30", "low|30", "close|30", "volume|30",
                        "open", "close[1]"]}
    req = urllib.request.Request("https://scanner.tradingview.com/uae/scan",
                                 data=json.dumps(body).encode(),
                                 headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    out, seen = [], set()
    for item in data.get("data", []):
        t, mkt = cands.get(item["s"], (None, None))
        ts, o, h, l, c, v, day_open, prev_close = item["d"]
        if t is None or t in seen or ts is None or c is None:
            continue
        seen.add(t)
        bt = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(DUBAI)
        out.append({"ticker": t, "market": mkt, "bar_time": bt.strftime("%Y-%m-%d %H:%M"),
                    "date": bt.strftime("%Y-%m-%d"), "open": o, "high": h, "low": l, "close": c,
                    "volume": int(v or 0), "day_open": day_open, "prev_close": prev_close})
    return out


def main():
    rows = {}
    if os.path.exists(OUT):
        with open(OUT, newline="") as f:
            for r in csv.DictReader(f):
                rows[(r["ticker"], r["bar_time"])] = r
    live = scan()
    for r in live:
        rows[(r["ticker"], r["bar_time"])] = r
    dates = sorted({r["date"] for r in rows.values()})[-KEEP_DAYS:]
    keep = sorted((r for r in rows.values() if r["date"] in dates),
                  key=lambda r: (r["ticker"], r["bar_time"]))
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(keep)
    print(f"intraday: {len(live)} live bars, {len(keep)} rows kept over {len(dates)} days")


if __name__ == "__main__":
    main()
