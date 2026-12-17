#!/usr/bin/env bash
# Roll back to the previously deployed application image (tagged :previous by deploy.sh).
# Database migrations are forward-only and additive, so the old image keeps working with the new schema.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! docker image inspect paylink-app:previous >/dev/null 2>&1; then
  echo "No previous image to roll back to." >&2
  exit 1
fi
docker tag paylink-app:previous paylink-app:latest
docker compose up -d --no-build --force-recreate app worker
for i in $(seq 1 30); do
  curl -fsS http://localhost:8000/health >/dev/null 2>&1 && { echo "Rollback healthy."; exit 0; }
  sleep 2
done
echo "Rollback did not become healthy." >&2
exit 1
