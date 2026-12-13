"""Email notifications for the Financial Market Watchlist (UAE stocks, DFM + ADX).

Two modes, both sent through the Brevo transactional API (the same service as Gold Signal):

  python notify.py alerts    1% move alerts from the latest 30-min intraday bars.
                             Change = latest close vs previous close. Each ticker alerts once per
                             level (1%, 2%, 3% ...) per direction per day; all new hits of one run
                             go in one email; at most MAX_ALERT_EMAILS alert emails a day.
  python notify.py summary   End-of-session summary (top movers, breadth, volume, alert hits).
                             Sent once a day, only after SUMMARY_AFTER (Dubai) and only if today
                             is a trading day in the daily CSVs.

Options: --dry-run (write HTML previews to ./preview/, send nothing, do not change state),
         --force (summary: ignore the time gate and the already-sent flag).

Environment (GitHub secrets): BREVO_API_KEY, ALERT_TO (comma-separated emails).
SENDER_EMAIL (a Brevo-verified sender) is required to send; optional SENDER_NAME.
Without BREVO_API_KEY, ALERT_TO or SENDER_EMAIL the script exits quietly.
DATA_DIR: folder holding the CSVs and alerts_state.json (default: this folder).
State: alerts_state.json (committed by the workflow so runs do not repeat alerts).
"""
import csv, html, json, math, os, sys, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR") or HERE  # folder with the CSVs and alerts_state.json
DUBAI = timezone(timedelta(hours=4))
STATE = os.path.join(DATA, "alerts_state.json")
INTRADAY = os.path.join(DATA, "intraday_30m.csv")
DAILY = [("DFM", os.path.join(DATA, "dfm_daily.csv")), ("ADX", os.path.join(DATA, "adx_daily.csv"))]

ALERT_STEP_PCT = 1.0        # alert at every full 1% step away from the previous close
MAX_LEVEL = 10              # ignore steps beyond 10% (limit-type moves alert once at 10)
MAX_ALERT_EMAILS = 6        # per day; hits beyond the cap still show in the summary
STALE_MIN = 45              # skip alerts if the newest bar started more than this many minutes ago
SUMMARY_AFTER = (15, 5)     # Dubai time; the market closes 15:00 (Mon-Fri)
TOP_N = 5

DISCLAIMER = ("معلومات وقراءة للبيانات فقط، مش نصيحة استثمارية ولا توصية بالشراء أو البيع. "
              "القرار قرارك.")
SOURCE = "المصدر: TradingView (شموع 30 دقيقة) و stockanalysis.com. الأسعار بالدرهم."
WEEKDAY_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]

GREEN, RED, AMBER, ACCENT = "#4ADE80", "#F87171", "#FBBF24", "#FF6B1A"
TXT, MUTED, BG, CARD, LINE = "#F8FAFC", "#A3B0C2", "#0A0E17", "#111827", "#1F2937"


# ---------------------------------------------------------------- helpers
def now_dubai():
    fake = os.environ.get("NOTIFY_NOW")  # testing only: "YYYY-MM-DD HH:MM" Dubai time
    if fake:
        return datetime.strptime(fake, "%Y-%m-%d %H:%M").replace(tzinfo=DUBAI)
    return datetime.now(DUBAI)


def fnum(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def load_state(today):
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    if s.get("date") != today:
        s = {"date": today, "levels": {}, "hits": [], "alert_emails": 0, "summary_sent": False}
    return s


def save_state(s):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def pct(v, d=2):
    return f"{v:+.{d}f}%"


def color(v):
    return GREEN if v > 0 else RED if v < 0 else MUTED


def ltr(s):
    return f"<span dir='ltr' style='unicode-bidi:isolate'>{s}</span>"


def send(subject, body_html, text, dry_run, tag):
    if dry_run:
        os.makedirs(os.path.join(HERE, "preview"), exist_ok=True)
        p = os.path.join(HERE, "preview", f"{tag}.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(body_html)
        print(f"[dry-run] {subject} -> {p}")
        return True
    key, to = os.environ.get("BREVO_API_KEY", ""), os.environ.get("ALERT_TO", "")
    rcpt = [{"email": e.strip()} for e in to.split(",") if "@" in e]
    body = {"sender": {"name": os.environ.get("SENDER_NAME") or "Market Watchlist",
                       "email": os.environ.get("SENDER_EMAIL")},
            "to": rcpt, "subject": subject, "htmlContent": body_html, "textContent": text}
    req = urllib.request.Request("https://api.brevo.com/v3/smtp/email",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"api-key": key, "accept": "application/json",
                                          "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            ok = 200 <= r.status < 300
            print(f"brevo: HTTP {r.status}")
            return ok
    except Exception as e:  # never print the key; the error text from Brevo is safe
        print(f"brevo send failed: {e}")
        return False


def shell(title, subtitle, inner):
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title></head>
<body style="margin:0;padding:0;background:{BG};font-family:Tahoma,'Segoe UI',Arial,sans-serif;color:{TXT}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG}"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:{CARD};border:1px solid {LINE};border-radius:16px">
<tr><td style="padding:22px 26px 6px;text-align:right">
<div style="color:{ACCENT};font-size:13px;font-weight:700;letter-spacing:.5px">Financial Market Watchlist</div>
<div style="font-size:22px;font-weight:700;margin-top:4px">{html.escape(title)}</div>
<div style="color:{MUTED};font-size:13px;margin-top:2px">{subtitle}</div></td></tr>
{inner}
<tr><td style="padding:18px 26px 22px;text-align:right;color:{MUTED};font-size:11px;line-height:1.7;border-top:1px solid {LINE}">
{DISCLAIMER}<br>{SOURCE}<br>المعلومات دي معمولة بشكل آلي ومش من مستشار مالي مرخّص.</td></tr>
</table></td></tr></table></body></html>"""


def section(title):
    return (f"<tr><td style='padding:16px 26px 4px;text-align:right;color:{ACCENT};"
            f"font-size:14px;font-weight:700'>{title}</td></tr>")


def table(headers, rows):
    th = "".join(f"<th style='padding:6px 4px;text-align:right;color:{MUTED};font-size:12px;"
                 f"font-weight:600'>{h}</th>" for h in headers)
    tr = ""
    for r in rows:
        tr += "<tr>" + "".join(
            f"<td style='padding:7px 4px;border-top:1px solid {LINE};font-size:13px;text-align:right;"
            f"white-space:nowrap;color:{c or TXT};font-weight:{w}'>{v}</td>" for v, c, w in r) + "</tr>"
    return (f"<tr><td style='padding:0 26px'><table role='presentation' width='100%' cellpadding='0' "
            f"cellspacing='0' style='border-collapse:collapse'><tr>{th}</tr>{tr}</table></td></tr>")


# ---------------------------------------------------------------- data
def latest_bars(today):
    """Newest bar per ticker for today: {ticker: row}."""
    out = {}
    if not os.path.exists(INTRADAY):
        return out
    with open(INTRADAY, newline="") as f:
        for r in csv.DictReader(f):
            if r["date"] != today:
                continue
            if r["ticker"] not in out or r["bar_time"] > out[r["ticker"]]["bar_time"]:
                out[r["ticker"]] = r
    return out


def daily_moves(today):
    """Per ticker: today's close vs previous close, volume vs 20-session average."""
    res = []
    for mkt, path in DAILY:
        by = {}
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                by.setdefault(r["ticker"], []).append(r)
        for t, rows in by.items():
            rows.sort(key=lambda r: r["date"])
            if rows[-1]["date"] != today or len(rows) < 2:
                continue
            c, pc = fnum(rows[-1]["close"]), fnum(rows[-2]["close"])
            if not c or not pc:
                continue
            vols = [fnum(r["volume"]) or 0 for r in rows[-21:-1]]
            avg = sum(vols) / len(vols) if vols else 0
            v = fnum(rows[-1]["volume"]) or 0
            res.append({"ticker": t, "market": mkt, "close": c, "prev": pc,
                        "pct": (c / pc - 1) * 100, "vol_x": v / avg if avg else None})
    return res


# ---------------------------------------------------------------- alerts
def run_alerts(dry_run):
    now = now_dubai()
    today = now.strftime("%Y-%m-%d")
    st = load_state(today)
    bars = latest_bars(today)
    if not bars:
        print("alerts: no bars for today")
        return
    newest = max(datetime.strptime(b["bar_time"], "%Y-%m-%d %H:%M").replace(tzinfo=DUBAI)
                 for b in bars.values())
    if (now - newest).total_seconds() > STALE_MIN * 60:
        print(f"alerts: data stale (newest bar {newest:%H:%M}), skipping")
        return
    hits = []
    for t, b in sorted(bars.items()):
        c, pc = fnum(b["close"]), fnum(b["prev_close"])
        if not c or not pc:
            continue
        chg = (c / pc - 1) * 100
        level = min(int(abs(chg) // ALERT_STEP_PCT), MAX_LEVEL)
        d = "up" if chg > 0 else "down"
        done = st["levels"].get(t, {}).get(d, 0)
        if level >= 1 and level > done:
            hits.append({"ticker": t, "market": b["market"], "dir": d, "level": level, "pct": round(chg, 2),
                         "close": c, "prev": pc, "time": b["bar_time"][11:]})
    if not hits:
        print(f"alerts: no new hits ({len(bars)} tickers checked)")
        return
    capped = st["alert_emails"] >= MAX_ALERT_EMAILS
    sent = False
    if not capped:
        up = sum(h["dir"] == "up" for h in hits)
        subject = (f"تنبيه حركة: {len(hits)} سهم عدّى ±1% "
                   f"({up} صعود / {len(hits) - up} هبوط)" if len(hits) > 1 else
                   f"تنبيه حركة: {hits[0]['ticker']} {pct(hits[0]['pct'])}")
        rows = [[(f"<b>{h['ticker']}</b> <span style='color:{MUTED};font-size:11px'>{h['market']}</span>", None, 400),
                 (ltr(pct(h["pct"])), color(h["pct"]), 700),
                 (ltr(f"{h['close']:g}"), None, 400), (ltr(f"{h['prev']:g}"), MUTED, 400),
                 (ltr(h["time"]), MUTED, 400)] for h in sorted(hits, key=lambda h: -abs(h["pct"]))]
        inner = (section("الأسهم اللي عدّت مستوى جديد") +
                 table(["السهم", "التغير", "آخر سعر", "إقفال امبارح", "شمعة"], rows) +
                 f"<tr><td style='padding:10px 26px 0;text-align:right;color:{MUTED};font-size:12px'>"
                 f"التنبيه بيتبعت مرة واحدة لكل سهم عند كل 1% جديد في نفس الاتجاه. "
                 f"إيميل التنبيه رقم {st['alert_emails'] + 1} من {MAX_ALERT_EMAILS} النهارده.</td></tr>")
        text = "\n".join(f"{h['ticker']} {pct(h['pct'])} (last {h['close']:g}, prev {h['prev']:g})" for h in hits)
        sent = send(subject, shell("تنبيه حركة 1%", f"{WEEKDAY_AR[now.weekday()]} {ltr(today)} · {ltr(now.strftime('%H:%M'))} دبي", inner),
                    text + "\n\n" + DISCLAIMER, dry_run, "alert")
        if not sent:
            return  # try again on the next run
    else:
        print("alerts: daily email cap reached; hits kept for the summary")
    if dry_run:
        return
    for h in hits:
        st["levels"].setdefault(h["ticker"], {})[h["dir"]] = h["level"]
        st["hits"].append({**h, "emailed": sent})
    if sent:
        st["alert_emails"] += 1
    save_state(st)
    print(f"alerts: {len(hits)} new hits, emailed={sent}")


# ---------------------------------------------------------------- summary
def run_summary(dry_run, force):
    now = now_dubai()
    today = now.strftime("%Y-%m-%d")
    st = load_state(today)
    if st.get("summary_sent") and not force:
        print("summary: already sent today")
        return
    if (now.hour, now.minute) < SUMMARY_AFTER and not force:
        print("summary: before the close, skipping")
        return
    mv = daily_moves(today)
    if len(mv) < 18:
        print(f"summary: only {len(mv)} tickers have today's bar, not a trading day or data missing")
        return
    mv.sort(key=lambda m: -m["pct"])
    up = [m for m in mv if m["pct"] > 0]
    dn = [m for m in mv if m["pct"] < 0]
    flat = len(mv) - len(up) - len(dn)
    avg = sum(m["pct"] for m in mv) / len(mv)

    def mrow(m):
        return [(f"<b>{m['ticker']}</b> <span style='color:{MUTED};font-size:11px'>{m['market']}</span>", None, 400),
                (ltr(pct(m["pct"])), color(m["pct"]), 700), (ltr(f"{m['close']:g}"), None, 400),
                (ltr(f"{m['vol_x']:.1f}×") if m["vol_x"] else "-", MUTED, 400)]

    heads = ["السهم", "التغير", "الإقفال", "الحجم / متوسط 20"]
    breadth = ""
    for mkt in ("DFM", "ADX"):
        s = [m for m in mv if m["market"] == mkt]
        if s:
            u, d = sum(m["pct"] > 0 for m in s), sum(m["pct"] < 0 for m in s)
            breadth += (f"<div style='margin-top:4px'>{mkt}: <span style='color:{GREEN}'>{u} طالع</span> · "
                        f"<span style='color:{RED}'>{d} نازل</span> · {len(s) - u - d} ثابت</div>")
    kpi = (f"<tr><td style='padding:10px 26px;text-align:right;font-size:14px;line-height:1.8'>"
           f"<div style='font-size:16px'><span style='color:{GREEN};font-weight:700'>{len(up)}</span> طالع · "
           f"<span style='color:{RED};font-weight:700'>{len(dn)}</span> نازل · {flat} ثابت "
           f"<span style='color:{MUTED}'>من {len(mv)} سهم</span></div>"
           f"<div>متوسط تغير الأسهم (وزن متساوي): <b style='color:{color(avg)}'>{ltr(pct(avg))}</b></div>"
           f"{breadth}</td></tr>")
    inner = kpi + section("أعلى صعود") + table(heads, [mrow(m) for m in mv[:TOP_N] if m["pct"] > 0] or
                                               [[("مفيش أسهم طالعة النهارده", MUTED, 400)]])
    inner += section("أعلى هبوط") + table(heads, [mrow(m) for m in reversed(mv[-TOP_N:]) if m["pct"] < 0] or
                                          [[("مفيش أسهم نازلة النهارده", MUTED, 400)]])
    vol = sorted([m for m in mv if m["vol_x"] and m["vol_x"] >= 1.5], key=lambda m: -m["vol_x"])[:TOP_N]
    if vol:
        inner += section("حجم تداول أعلى من المعتاد (1.5× أو أكتر)") + table(heads, [mrow(m) for m in vol])
    hits = st.get("hits", [])
    if hits:
        best = {}
        for h in hits:  # highest level reached per ticker/direction
            k = (h["ticker"], h["dir"])
            if k not in best or h["level"] > best[k]["level"]:
                best[k] = h
        rows = [[(f"<b>{h['ticker']}</b>", None, 400),
                 (("▲ " if h["dir"] == "up" else "▼ ") + f"{h['level']}%", GREEN if h["dir"] == "up" else RED, 700),
                 (ltr(h["time"]), MUTED, 400), ("اتبعت" if h["emailed"] else "فوق الحد", MUTED, 400)]
                for h in sorted(best.values(), key=lambda h: (h["ticker"], h["dir"]))]
        inner += section(f"تنبيهات 1% النهارده ({len(best)})") + table(["السهم", "أعلى مستوى", "أول مرة", "الإيميل"], rows)
    else:
        inner += section("تنبيهات 1% النهارده") + table([], [[("مفيش سهم عدّى 1% خلال الجلسة (حسب لقطات كل 10 دقايق).", MUTED, 400)]])
    top, bot = mv[0], mv[-1]
    subject = (f"ملخص السوق {today}: {len(up)} طالع / {len(dn)} نازل · "
               f"الأعلى {top['ticker']} {pct(top['pct'], 1)} · الأقل {bot['ticker']} {pct(bot['pct'], 1)}")
    text = (f"Up {len(up)} / Down {len(dn)} / Flat {flat} of {len(mv)}. Avg {pct(avg)}.\n" +
            "\n".join(f"{m['ticker']} {pct(m['pct'])}" for m in mv) + "\n\n" + DISCLAIMER)
    ok = send(subject, shell("ملخص نهاية الجلسة", f"{WEEKDAY_AR[now.weekday()]} {ltr(today)} · DFM + ADX", inner),
              text, dry_run, "summary")
    if ok and not dry_run:
        st["summary_sent"] = True
        save_state(st)
    print(f"summary: sent={ok}")


def main():
    args = sys.argv[1:]
    mode = args[0] if args else ""
    dry, force = "--dry-run" in args, "--force" in args
    if mode not in ("alerts", "summary"):
        sys.exit("usage: python notify.py alerts|summary [--dry-run] [--force]")
    if not dry and not (os.environ.get("BREVO_API_KEY") and os.environ.get("ALERT_TO") and os.environ.get("SENDER_EMAIL")):
        print(f"{mode}: BREVO_API_KEY, ALERT_TO or SENDER_EMAIL not set, skipping")
        return
    run_alerts(dry) if mode == "alerts" else run_summary(dry, force)


if __name__ == "__main__":
    main()
