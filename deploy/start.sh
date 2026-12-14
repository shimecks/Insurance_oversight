#!/bin/bash
# Starts the API on localhost and the dashboard on the public port. If either stops, the machine restarts.
set -e

# The volume keeps the claims, paused runs and the AI spend across restarts. A new volume gets the demo dataset.
cd /app/backend
if [ ! -f "$CLAIMS_DB" ]; then
  python -m claims.data load --path "$CLAIMS_DB"
fi

python -m uvicorn claims.api.app:app --host 127.0.0.1 --port 8000 &

# Open the public port only once the API answers, so a visitor waking the machine never sees an error.
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/team')" 2>/dev/null; do
  sleep 0.5
done

cd /app/dashboard
node node_modules/next/dist/bin/next start --hostname 0.0.0.0 --port 8080 &

wait -n
exit 1
