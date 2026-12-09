#!/usr/bin/env bash
set -euo pipefail

export PATH="/Library/Frameworks/Python.framework/Versions/3.14/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

if [ -f "$HOME/.zshrc" ]; then
  eval "$(grep -E '^export SPOTIFY_' "$HOME/.zshrc" || true)"
fi

cd "$(dirname "$0")/.."

python3 scripts/sync_shelves.py

if [ -f "scripts/sync_dispatches.py" ]; then
  python3 scripts/sync_dispatches.py
fi

if [ -n "$(git status --porcelain data/ images/)" ]; then
  git pull --rebase --autostash origin main
  git add data/ images/
  git commit -m "Sync Dispatches shelves and media ($(date '+%Y-%m-%d %H:%M'))"
  git push origin main
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Pushed updated Dispatches data to GitHub."
else
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] No new Letterboxd or Spotify changes to push."
fi
