import csv, os, re, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

GULF = timezone(timedelta(hours=4))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
OUTDIR = os.environ.get("DATA_DIR") or os.path.dirname(os.path.abspath(__file__))

MARKETS = {
    "MARKET_DFM": "Dubai Financial Market",
    "MARKET_ADX": "Abu Dhabi Securities Exchange",
}

MARKET_KEYWORDS = {
    "MARKET_DFM": ["Dubai Financial Market", r"\bDFM\b", "Dubai stock", "Dubai shares", "Dubai markets"],
    "MARKET_ADX": ["Abu Dhabi Securities Exchange", r"\bADX\b", "Abu Dhabi stock", "Abu Dhabi shares", "Abu Dhabi markets"],
}

# True macro/global coverage, independent of any single ticker or local market.
# Every row written under one of these keys applies to every ticker (see the
# DAX model's NewsCount7D/NewsSentiment7D/NewsMacroCount7D, which match any
# Key starting with "MACRO_" regardless of the selected ticker). The query
# itself is specific enough that no extra relevance filter is applied.
MACRO_QUERIES = {
    "MACRO_OIL": '"oil prices" OR "Brent crude" OR OPEC',
    "MACRO_FED": '"Federal Reserve" OR "Fed interest rate" OR "US inflation"',
    "MACRO_GEO": '"Middle East" (conflict OR geopolitical OR tensions OR sanctions)',
}

DFM_NAMES = {
    "TALABAT": "Talabat Holding",
    "EMAAR": "Emaar Properties",
    "EMAARDEV": "Emaar Development",
    "DIB": "Dubai Islamic Bank",
    "DU": "du Emirates Integrated Telecommunications",
    "SALIK": "Salik Company Dubai toll",
    "AIRARABIA": "Air Arabia",
    "AMANAT": "Amanat Holdings",
    "SALAMA": "Salama Islamic Arab Insurance",
    "DEYAAR": "Deyaar Development",
    "WATANIA": "Watania International Holding",
    "EMIRATESNBD": "Emirates NBD",
    "DEWA": "Dubai Electricity and Water Authority",
    "MASQ": "Mashreq bank",
    "CBD": "Commercial Bank of Dubai",
    "PARKIN": "Parkin Company Dubai",
    "ETIHADENERGY": "Etihad Energy Holding",
}

ADX_NAMES = {
    "ADCB": "Abu Dhabi Commercial Bank",
    "ADIB": "Abu Dhabi Islamic Bank",
    "ADNOCDIST": "ADNOC Distribution",
    "ADNOCDRILL": "ADNOC Drilling",
    "ADNOCGAS": "ADNOC Gas",
    "ADNOCLS": "ADNOC Logistics Services",
    "DANA": "Dana Gas",
    "EAND": "e& Emirates Telecommunications Group",
    "FAB": "First Abu Dhabi Bank",
    "2POINTZERO": "Two Point Zero Group",
    "ALDAR": "Aldar Properties",
    "FERTIGLB": "Fertiglobe",
    "SPACE42": "Space42",
    "AMR": "Americana Restaurants",
    "WAHA": "Waha Capital",
    "AGILITY": "Agility Global",
    "ESHRAQ": "Eshraq Investments",
    "PUREHEALTH": "PureHealth",
    "ADSB": "Abu Dhabi Ship Building",
    "NMDC": "NMDC Group",
    "NMDCENR": "NMDC Energy",
    "BOROUGE": "Borouge",
    "EMSTEEL": "EMSTEEL",
    "ALPHADHABI": "Alpha Dhabi Holding",
    "EMOBILITY": "Emirates Mobility",
    "IHC": "International Holding Company",
    "MODON": "Modon Holding",
    "ADPORTS": "AD Ports Group",
    "PRESIGHT": "Presight AI",
    "MANAZEL": "Manazel PJSC",
    "ALPHADATA": "Alpha Data PJSC",
}

# Keywords/patterns a headline must contain (case-insensitive substring, or a
# \b-wrapped regex for a short all-caps ticker) to be accepted as genuinely
# about that company. Google News RSS falls back to loose/unrelated matches
# when exact hits are scarce, so this filter is what keeps results honest.
MATCH_KEYWORDS = {
    "TALABAT": ["Talabat"],
    "EMAAR": ["Emaar Properties"],
    "EMAARDEV": ["Emaar Development"],
    "DIB": ["Dubai Islamic Bank", r"\bDIB\b"],
    "DU": ["Emirates Integrated Telecommunications"],
    "SALIK": ["Salik"],
    "AIRARABIA": ["Air Arabia"],
    "AMANAT": ["Amanat Holdings", "Amanat"],
    "SALAMA": ["Salama"],
    "DEYAAR": ["Deyaar"],
    "WATANIA": ["Watania"],
    "ADCB": ["Abu Dhabi Commercial Bank", r"\bADCB\b"],
    "ADIB": ["Abu Dhabi Islamic Bank", r"\bADIB\b"],
    "ADNOCDIST": ["ADNOC Distribution"],
    "ADNOCDRILL": ["ADNOC Drilling"],
    "ADNOCGAS": ["ADNOC Gas"],
    "ADNOCLS": ["ADNOC Logistics"],
    "DANA": ["Dana Gas"],
    "EAND": ["e&", "Emirates Integrated Telecommunications", r"\bEAND\b"],
    "FAB": ["First Abu Dhabi Bank", r"\bFAB\b"],
    "2POINTZERO": ["Two Point Zero", "2point0"],
    "ALDAR": ["Aldar"],
    "FERTIGLB": ["Fertiglobe"],
    "SPACE42": ["Space42", "Space 42"],
    "AMR": ["Americana Restaurants"],
    "WAHA": ["Waha Capital"],
    "AGILITY": ["Agility Global"],
    "ESHRAQ": ["Eshraq"],
    "PUREHEALTH": ["PureHealth", "Pure Health"],
    "ADSB": ["Abu Dhabi Ship Building", r"\bADSB\b"],
    "NMDC": ["NMDC Group", r"\bNMDC\b"],
    "NMDCENR": ["NMDC Energy"],
    "BOROUGE": ["Borouge"],
    "EMSTEEL": ["EMSTEEL", "Emirates Steel"],
    "ALPHADHABI": ["Alpha Dhabi"],
    "EMOBILITY": ["Emirates Mobility", "Emirates Driving"],
    "EMIRATESNBD": ["Emirates NBD", r"\bENBD\b"],
    "DEWA": ["Dubai Electricity", r"\bDEWA\b"],
    "MASQ": ["Mashreq"],
    "CBD": ["Commercial Bank of Dubai", r"\bCBD\b"],
    "PARKIN": ["Parkin"],
    "ETIHADENERGY": ["Etihad Energy", "Gulf Navigation"],
    "IHC": ["International Holding", r"\bIHC\b"],
    "MODON": ["Modon"],
    "ADPORTS": ["AD Ports", "Abu Dhabi Ports"],
    "PRESIGHT": ["Presight"],
    "MANAZEL": ["Manazel"],
    "ALPHADATA": ["Alpha Data"],
}


def is_relevant(headline, keywords):
    for kw in keywords:
        if kw.startswith(r"\b"):
            if re.search(kw, headline):
                return True
        elif kw.lower() in headline.lower():
            return True
    return False


# Phrase matches are checked before single-word matches, since a multi-word hit
# is rarely ambiguous ("beats estimates" is unambiguously positive even though
# "estimates" alone is neutral). Single words are matched on a word boundary so
# "lower" doesn't fire from inside "lowercase" etc.
POS_PHRASES = ["record high", "top gainer", "best performer", "strong demand",
               "beats estimate", "beats estimates", "beat estimates", "raises guidance",
               "raises outlook", "profit rise", "profit up", "net profit rise",
               "post-holiday rebound"]
NEG_PHRASES = ["record low", "worst performer", "misses estimate", "misses estimates",
               "cuts guidance", "cuts outlook", "guidance cut", "profit fall",
               "profit down", "net loss", "under investigation", "halts trading"]

POS_WORDS = ["rise", "rises", "rising", "risen", "gain", "gains", "gaining", "jump", "jumps",
             "jumping", "surge", "surges", "surging", "soar", "soars", "soaring", "climb",
             "climbs", "climbing", "rally", "rallies", "rallying", "rebound", "rebounds",
             "rebounding", "higher", "beats", "beat", "boost", "boosts", "boosted", "upgrade",
             "upgrades", "upgraded", "bullish", "outperform", "outperforms", "outperformed",
             "expand", "expands", "expanding", "advance", "advances", "advancing", "strengthen",
             "strengthens", "strengthened"]
NEG_WORDS = ["fall", "falls", "falling", "fell", "drop", "drops", "dropping", "decline",
             "declines", "declining", "down", "lower", "plunge", "plunges", "plunging",
             "slump", "slumps", "slumping", "slide", "slides", "sliding", "tumble", "tumbles",
             "tumbling", "misses", "miss", "cut", "cuts", "loss", "losses", "downgrade",
             "downgrades", "downgraded", "bearish", "underperform", "underperforms",
             "underperformed", "laggard", "warns", "warned", "scraps", "probe", "lawsuit",
             "fine", "fined", "penalty"]

_NEG_RE = {w: re.compile(r"\b" + re.escape(w) + r"\b", re.IGNORECASE) for w in POS_WORDS + NEG_WORDS}
# A short negator just before the word flips or cancels it (keeps the classifier
# from scoring "fails to rise" or "no longer falling" the wrong way).
_NEGATORS = ("not ", "no longer ", "fail to ", "fails to ", "failed to ", "unable to ",
             "struggles to ", "struggling to ")


def _negated(headline_lower, match_start):
    window = headline_lower[max(0, match_start - 20):match_start]
    return any(neg in window for neg in _NEGATORS)


def sentiment(headline):
    h = headline.lower()
    for p in NEG_PHRASES:
        if p in h:
            return -1
    for p in POS_PHRASES:
        if p in h:
            return 1
    neg_hit = False
    pos_hit = False
    for w in NEG_WORDS:
        m = _NEG_RE[w].search(h)
        if m:
            if _negated(h, m.start()):
                pos_hit = True
            else:
                neg_hit = True
            break
    for w in POS_WORDS:
        m = _NEG_RE[w].search(h)
        if m:
            if _negated(h, m.start()):
                neg_hit = True
            else:
                pos_hit = True
            break
    if neg_hit and not pos_hit:
        return -1
    if pos_hit and not neg_hit:
        return 1
    return 0


def fetch_news(query):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query + " when:3d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        xml_data = r.read()
    root = ET.fromstring(xml_data)
    items = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        src_el = item.find("source")
        src = src_el.text.strip() if src_el is not None and src_el.text else ""
        if not src and " - " in title:
            title, src = title.rsplit(" - ", 1)
        try:
            dt = datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        gulf_date = dt.astimezone(GULF).date().isoformat()
        items.append({"headline": title, "source": src, "date": gulf_date,
                      "pubdt": dt.isoformat()})
    # newest first
    items.sort(key=lambda x: x["pubdt"], reverse=True)
    return items


def load_existing(path):
    existing = {}
    if os.path.exists(path):
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                existing[(row["key"], row["date"])] = row
    return existing


def main():
    news_path = os.path.join(OUTDIR, "uae_stock_news.csv")
    existing = load_existing(news_path)
    today = datetime.now(GULF).date().isoformat()

    queries = []
    for k, name in MARKETS.items():
        queries.append((k, f'"{name}"', MARKET_KEYWORDS.get(k), None))
    for k, name in DFM_NAMES.items():
        queries.append((k, f'"{name}"', MATCH_KEYWORDS.get(k), None))
    for k, name in ADX_NAMES.items():
        queries.append((k, f'"{name}"', MATCH_KEYWORDS.get(k), None))
    for k, q in MACRO_QUERIES.items():
        # Cap macro keys to the freshest few headlines per run — global oil/Fed/
        # geopolitics volume is high and would otherwise flood the feed.
        queries.append((k, q, None, 6))

    for key, query, keywords, cap in queries:
        try:
            items = fetch_news(query)
            if keywords:
                before = len(items)
                items = [it for it in items if is_relevant(it["headline"], keywords)]
                print(f"{key}: {before} fetched, {len(items)} passed relevance filter")
            else:
                print(f"{key}: {len(items)} headlines fetched")
            if cap:
                items = items[:cap]
        except Exception as e:
            print(f"{key} FAILED: {e}")
            continue
        for it in items:
            k = (key, it["date"])
            # Keep the first headline ever captured for a past day (preserve history);
            # for today, keep refreshing with the newest headline each run.
            if k not in existing or it["date"] == today:
                existing[k] = {"key": key, "date": it["date"], "headline": it["headline"],
                                "source": it["source"], "mv": sentiment(it["headline"]),
                                "pubdt": it["pubdt"]}

    rows = sorted(existing.values(), key=lambda r: (r["key"], r["date"]))
    with open(news_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["key", "date", "headline", "source", "mv", "pubdt"])
        w.writeheader()
        w.writerows(rows)
    print(f"Total news rows: {len(rows)}")


if __name__ == "__main__":
    main()
