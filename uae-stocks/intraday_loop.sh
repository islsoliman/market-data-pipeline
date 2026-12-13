#!/usr/bin/env bash
# Runs inside one GitHub Actions job for the whole trading session, because scheduled
# workflows are often delayed by 30-60+ min. Every 10 min: intraday 30-min bars;
# every 30 min: daily prices (today's live bar). Stops at 15:20 Dubai (11:20 UTC).
#
# The code lives in this (public) repo; the CSVs live in the private data repo, checked out
# by the workflow at $DATA_REPO (default ./data). Scripts write to $DATA_DIR inside it.
set -u
DATA_REPO="${DATA_REPO:-data}"
export DATA_DIR="${DATA_DIR:-$PWD/$DATA_REPO/uae-stocks}"
git -C "$DATA_REPO" config user.name "uae-stocks-bot"
git -C "$DATA_REPO" config user.email "uae-stocks-bot@users.noreply.github.com"

push_data() {  # commit the given files (paths relative to the data repo) and push with retries
  git -C "$DATA_REPO" add "$@"
  git -C "$DATA_REPO" diff --cached --quiet && return 0
  git -C "$DATA_REPO" commit -q -m "Update UAE intraday 30-min bars"
  for n in 1 2 3; do git -C "$DATA_REPO" pull -q --rebase origin main && git -C "$DATA_REPO" push -q && break; sleep 5; done
}

i=0
while [ "$(date -u +%H%M)" -lt 1120 ]; do
  if [ "$(date -u +%H%M)" -ge 0555 ]; then
    (cd uae-stocks && python fetch_intraday.py) || echo "intraday fetch failed"
    files="uae-stocks/intraday_30m.csv uae-stocks/alerts_state.json"
    if [ $((i % 3)) -eq 0 ]; then
      (cd uae-stocks && python fetch_prices.py) || echo "prices fetch failed"
      files="$files uae-stocks/dfm_daily.csv uae-stocks/adx_daily.csv"
    fi
    (cd uae-stocks && python notify.py alerts) || echo "alerts failed"
    push_data $files
    i=$((i + 1))
  fi
  # sleep to the next 10-minute mark (+20 s so the bar has updated)
  now=$(date -u +%s); sleep $(( 600 - now % 600 + 20 ))
done
# final capture after the close, then the end-of-session summary email
(cd uae-stocks && python fetch_intraday.py && python fetch_prices.py) || true
(cd uae-stocks && python notify.py alerts && python notify.py summary) || echo "notify failed"
push_data uae-stocks/intraday_30m.csv uae-stocks/dfm_daily.csv uae-stocks/adx_daily.csv uae-stocks/alerts_state.json
