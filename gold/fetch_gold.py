import csv, json, os, sys, urllib.parse, urllib.request

KEY = os.environ.get("TWELVEDATA_API_KEY")
if not KEY:
    sys.exit("Missing TWELVEDATA_API_KEY secret")

params = {"symbol": "XAU/USD", "interval": "1day", "start_date": "2020-11-01",
          "outputsize": "5000", "order": "ASC", "timezone": "UTC", "apikey": KEY}
url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(params)
with urllib.request.urlopen(url, timeout=60) as r:
    data = json.load(r)

if data.get("status") != "ok":
    sys.exit("Twelve Data error: " + str(data.get("message")))

rows = data["values"]
if len(rows) < 500:
    sys.exit("Unexpected row count: %d" % len(rows))

with open("gold_daily.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["datetime", "open", "high", "low", "close"])
    for v in rows:
        w.writerow([v["datetime"], v["open"], v["high"], v["low"], v["close"]])
print("rows:", len(rows))
