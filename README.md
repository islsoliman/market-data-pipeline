# market-data-pipeline

Scheduled GitHub Actions jobs that collect market data for a personal Power BI dashboard:

- **UAE stocks (DFM + ADX)**: daily OHLCV, 30-minute intraday bars, news headlines with a simple
  sentiment tag, and basic fundamentals (`uae-stocks/`).
- **Gold (XAU/USD)**: daily candles from Twelve Data (`gold/`).
- **Email alerts**: optional 1% move alerts and an end-of-session summary via Brevo (`uae-stocks/notify.py`).

This repository holds **code only**. The collected data is written to a separate **private**
repository and is not published here. Third-party market data is subject to its providers' terms.

## How it runs

Each workflow checks out this repo plus the private data repo (into `./data`), runs the scripts
with `DATA_DIR` pointing inside it, then commits and pushes the changed files to the data repo.

| Workflow | Schedule (UTC, Mon-Fri) |
|---|---|
| `update_uae_stocks.yml` | 05:30, 05:50, every 20 min 06-11, 13:30 (off until switch-over) |
| `intraday_uae_stocks.yml` | one long job per session, 05:30-09:10 start times (off until switch-over) |
| `update_gold.yml` | manual only until switched over |

## Secrets

| Secret | Needed for |
|---|---|
| `DATA_REPO_TOKEN` | Fine-grained token: only the data repo, Contents: Read and write |
| `BREVO_API_KEY`, `ALERT_TO`, `SENDER_EMAIL` | Optional email alerts (skipped quietly if missing) |
| `TWELVEDATA_API_KEY` | Gold job |

## Run locally

```bash
pip install -r uae-stocks/requirements.txt
DATA_DIR=/path/to/data/uae-stocks python uae-stocks/fetch_prices.py
```
Without `DATA_DIR` the CSVs are written next to the scripts (git-ignored).
