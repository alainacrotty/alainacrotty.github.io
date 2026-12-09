#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

python3 scripts/sync_shelves.py

if [ -f "scripts/sync_dispatches.py" ]; then
  python3 scripts/sync_dispatches.py
fi

if [ -n "$(git status --porcelain data/ images/)" ]; then
  git add data/ images/
  git commit -m "Sync Dispatches shelves and media ($(date '+%Y-%m-%d %H:%M'))"
  git push origin main
  echo "Pushed updated Dispatches data to GitHub."
else
  echo "No new Letterboxd or Spotify changes to push."
fi
