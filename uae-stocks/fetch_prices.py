import csv, json, os, sys, urllib.request
from datetime import datetime, timezone

DFM_TICKERS = ["TALABAT", "EMAAR", "EMAARDEV", "DIB", "DU", "SALIK",
               "AIRARABIA", "AMANAT", "SALAMA", "DEYAAR", "WATANIA",
               "EMIRATESNBD", "DEWA", "MASQ", "CBD", "PARKIN", "ETIHADENERGY"]

ADX_TICKERS = ["ADCB", "ADIB", "ADNOCDIST", "ADNOCDRILL", "ADNOCGAS", "ADNOCLS",
               "DANA", "EAND", "FAB", "2POINTZERO", "ALDAR", "FERTIGLB",
               "SPACE42", "AMR", "WAHA",
               "AGILITY", "ESHRAQ", "PUREHEALTH", "ADSB", "NMDC", "NMDCENR",
               "BOROUGE", "EMSTEEL", "ALPHADHABI", "EMOBILITY",
               "IHC", "MODON", "ADPORTS", "PRESIGHT", "MANAZEL", "ALPHADATA"]

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
OUTDIR = os.environ.get("DATA_DIR") or os.path.dirname(os.path.abspath(__file__))


def fetch_dfm(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.AE?range=3y&interval=1d"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    result = data["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    rows = []
    for i in range(len(ts)):
        if q["close"][i] is None:
            continue
        d = datetime.fromtimestamp(ts[i], tz=timezone.utc).date().isoformat()
        rows.append([symbol, d, q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]])
    return rows


# stockanalysis.com still lists some ADX names under their old symbol
ADX_API_ALIAS = {"EAND": "ETISALAT"}


def fetch_adx(symbol, exchange="ADX"):
    """Full daily OHLCV history (~5 years) from stockanalysis.com's JSON API."""
    api_symbol = ADX_API_ALIAS.get(symbol, symbol)
    url = f"https://stockanalysis.com/api/symbol/a/{exchange}-{api_symbol}/history?range=5Y&period=daily"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    rows = []
    for p in data.get("data") or []:
        try:
            d = p["t"][:10]
            rows.append([symbol, d, float(p["o"]), float(p["h"]), float(p["l"]),
                         float(p["c"]), int(float(p.get("v") or 0))])
        except (KeyError, TypeError, ValueError):
            continue
    return rows


# TradingView symbol candidates (first one that answers wins)
TV_ALIAS = {"EAND": ["EAND", "ETISALAT"]}


def fetch_live(tickers, exchange="ADX"):
    """Today's intraday bar (15-min delayed) per ticker from TradingView's public scanner."""
    cands = {}
    for t in tickers:
        for c in TV_ALIAS.get(t, [t]):
            cands[f"{exchange}:{c}"] = t
    body = {"symbols": {"tickers": list(cands)},
            "columns": ["open", "high", "low", "close", "volume", "time"]}
    req = urllib.request.Request("https://scanner.tradingview.com/uae/scan",
                                 data=json.dumps(body).encode(),
                                 headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    rows = {}
    for item in data.get("data", []):
        t = cands.get(item["s"])
        o, h, l, c, v, ts = item["d"]
        if t is None or c is None or ts is None or t in rows:
            continue
        # bar time is the session open in UTC; shift to Dubai (UTC+4) for the trading date
        d = datetime.fromtimestamp(ts + 4 * 3600, tz=timezone.utc).date().isoformat()
        rows[t] = [t, d, o, h, l, c, int(v or 0)]
    return list(rows.values())


def load_existing(path):
    existing = {}
    if os.path.exists(path):
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                existing[(row["ticker"], row["date"])] = row
    return existing


def update_market(exchange, tickers, filename):
    """History from stockanalysis (merged into the existing CSV so nothing is lost) + today's live bar."""
    path = os.path.join(OUTDIR, filename)
    existing = load_existing(path)
    hist_keys = set()
    for t in tickers:
        try:
            rows = fetch_adx(t, exchange)
            print(f"{exchange} {t}: {len(rows)} rows fetched")
        except Exception as e:
            print(f"{exchange} {t} FAILED: {e}")
            continue
        for r in rows:
            key = (r[0], r[1])
            hist_keys.add(key)
            existing[key] = {"ticker": r[0], "date": r[1], "open": r[2], "high": r[3],
                             "low": r[4], "close": r[5], "volume": r[6]}

    # Today's live (15-min delayed) bar, refreshed each run, only where the history
    # source has no row for that date yet; the official close replaces it later.
    try:
        live = fetch_live(tickers, exchange)
        for r in live:
            key = (r[0], r[1])
            if key not in hist_keys:
                existing[key] = {"ticker": r[0], "date": r[1], "open": r[2], "high": r[3],
                                 "low": r[4], "close": r[5], "volume": r[6]}
        print(f"{exchange} live: {len(live)} quotes, missing: {sorted(set(tickers) - {r[0] for r in live})}")
    except Exception as e:
        print(f"{exchange} live FAILED: {e}")

    # Drop non-trading placeholder rows (zero volume) that older sources produced on holidays
    merged = sorted((r for r in existing.values() if str(r["volume"]) not in ("0", "0.0", "")),
                    key=lambda r: (r["ticker"], r["date"]))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["ticker", "date", "open", "high", "low", "close", "volume"])
        w.writeheader()
        w.writerows(merged)
    print(f"{exchange}: {len(merged)} rows written")


def main():
    update_market("DFM", DFM_TICKERS, "dfm_daily.csv")
    update_market("ADX", ADX_TICKERS, "adx_daily.csv")


if __name__ == "__main__":
    main()
