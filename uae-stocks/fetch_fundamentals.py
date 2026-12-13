import csv, os, re, time, urllib.request
from datetime import datetime, timezone, timedelta
from bs4 import BeautifulSoup

GULF = timezone(timedelta(hours=4))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
OUTDIR = os.environ.get("DATA_DIR") or os.path.dirname(os.path.abspath(__file__))

# ticker -> market ("dfm" / "adx"), matching fetch_prices.py / fetch_news.py scope
DFM_TICKERS = ["TALABAT", "EMAAR", "EMAARDEV", "DIB", "DU", "SALIK", "AIRARABIA",
               "AMANAT", "SALAMA", "DEYAAR", "WATANIA",
               "EMIRATESNBD", "DEWA", "MASQ", "CBD", "PARKIN", "ETIHADENERGY"]
ADX_TICKERS = ["ADCB", "ADIB", "ADNOCDIST", "ADNOCDRILL", "ADNOCGAS", "ADNOCLS",
               "DANA", "EAND", "FAB", "2POINTZERO", "ALDAR", "FERTIGLB",
               "SPACE42", "AMR", "WAHA",
               "AGILITY", "ESHRAQ", "PUREHEALTH", "ADSB", "NMDC", "NMDCENR",
               "BOROUGE", "EMSTEEL", "ALPHADHABI", "EMOBILITY",
               "IHC", "MODON", "ADPORTS", "PRESIGHT", "MANAZEL", "ALPHADATA"]

FIELDS = ["ticker", "market", "company_name", "market_cap", "revenue_ttm", "net_income", "eps",
          "shares_out", "pe_ratio", "forward_pe", "dividend_yield_pct",
          "ex_dividend_date", "week52_low", "week52_high", "beta",
          "industry", "sector", "analyst_rating", "price_target",
          "fetched_at"]


def parse_magnitude(s):
    """'123.74B' -> 123740000000.0, '8.84B' -> 8840000000.0, plain '6.39' -> 6.39"""
    if not s:
        return None
    s = s.strip().replace(",", "")
    m = re.match(r"^-?[\d.]+[BMK]?$", s)
    if not m:
        return None
    mult = {"B": 1e9, "M": 1e6, "K": 1e3}.get(s[-1], 1)
    numeric_part = s[:-1] if s[-1] in "BMK" else s
    try:
        return float(numeric_part) * mult
    except ValueError:
        return None


def first_token(value):
    return value.split(" ")[0] if value else None


def fetch_stats(market, ticker):
    url = f"https://stockanalysis.com/quote/{market}/{ticker}/"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read()
    soup = BeautifulSoup(html, "lxml")
    stats = {}
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) >= 2:
            label = tds[0].get_text(strip=True)
            # Some rows (Industry/Sector/Founded/...) have an extra empty <td>
            # between the label and the value, so take the first non-empty one.
            value = next(
                (t.get_text(" ", strip=True) for t in tds[1:] if t.get_text(strip=True)),
                "",
            )
            if label and label not in stats:
                stats[label] = value

    # Company name + exchange:ticker live in the page's <h1>, e.g.
    # "First Abu Dhabi Bank P.J.S.C. (ADX:FAB)" -> strip the "(MKT:TICKER)" suffix.
    h1 = soup.find("h1")
    if h1:
        stats["_h1_raw"] = h1.get_text(" ", strip=True)

    # Industry/Sector/Founded/Country live in <div class="col-span-1"><span
    # class="font-semibold">Label</span> <a-or-span>Value</a-or-span></div>
    # blocks, not table rows.
    for div in soup.find_all("div", class_="col-span-1"):
        label_span = div.find("span", class_="font-semibold")
        if not label_span:
            continue
        label = label_span.get_text(strip=True)
        value_tag = label_span.find_next_sibling()
        if value_tag and label not in stats:
            stats[label] = value_tag.get_text(strip=True)
    return stats


def build_row(market, ticker, stats, now_iso):
    week52 = stats.get("52-Week Range", "")
    low, high = (None, None)
    if " - " in week52:
        parts = week52.split(" - ")
        try:
            low, high = float(parts[0]), float(parts[1])
        except ValueError:
            pass

    dividend_raw = stats.get("Dividend", "")
    yield_match = re.search(r"\(([\d.]+)%\)", dividend_raw)
    dividend_yield_pct = float(yield_match.group(1)) if yield_match else None

    price_target_raw = stats.get("Price Target", "")
    price_target = None
    pt_match = re.match(r"^[\d.]+", price_target_raw)
    if pt_match:
        try:
            price_target = float(pt_match.group(0))
        except ValueError:
            pass

    company_name = None
    h1_raw = stats.get("_h1_raw", "")
    m = re.match(r"^(.*?)\s*\([A-Za-z0-9]+:[A-Za-z0-9]+\)\s*$", h1_raw)
    if m:
        company_name = m.group(1).strip()
    elif h1_raw:
        company_name = h1_raw.strip()

    return {
        "ticker": ticker,
        "market": market,
        "company_name": company_name,
        "market_cap": parse_magnitude(first_token(stats.get("Market Cap"))),
        "revenue_ttm": parse_magnitude(first_token(stats.get("Revenue (ttm)"))),
        "net_income": parse_magnitude(first_token(stats.get("Net Income"))),
        "eps": first_token(stats.get("EPS")),
        "shares_out": parse_magnitude(stats.get("Shares Out")),
        "pe_ratio": stats.get("PE Ratio"),
        "forward_pe": stats.get("Forward PE"),
        "dividend_yield_pct": dividend_yield_pct,
        "ex_dividend_date": stats.get("Ex-Dividend Date"),
        "week52_low": low,
        "week52_high": high,
        "beta": stats.get("Beta"),
        "industry": stats.get("Industry"),
        "sector": stats.get("Sector"),
        "analyst_rating": stats.get("Analysts"),
        "price_target": price_target,
        "fetched_at": now_iso,
    }


def main():
    out_path = os.path.join(OUTDIR, "uae_fundamentals.csv")
    now_iso = datetime.now(GULF).isoformat()
    rows = []

    for ticker in DFM_TICKERS:
        try:
            stats = fetch_stats("dfm", ticker)
            rows.append(build_row("dfm", ticker, stats, now_iso))
            print(f"DFM {ticker}: ok ({len(stats)} stats found)")
        except Exception as e:
            print(f"DFM {ticker} FAILED: {e}")
        time.sleep(1)

    for ticker in ADX_TICKERS:
        try:
            stats = fetch_stats("adx", ticker)
            rows.append(build_row("adx", ticker, stats, now_iso))
            print(f"ADX {ticker}: ok ({len(stats)} stats found)")
        except Exception as e:
            print(f"ADX {ticker} FAILED: {e}")
        time.sleep(1)

    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"Total fundamentals rows: {len(rows)}")


if __name__ == "__main__":
    main()
