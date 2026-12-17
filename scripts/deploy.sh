#!/usr/bin/env bash
# Local deployment used by the pipeline on `main` (self-hosted runner or a team laptop).
#   1. remember the running image as :previous      2. build + start the full stack
#   3. health check                                  4. on failure: roll back automatically
set -uo pipefail
cd "$(dirname "$0")/.."

if docker image inspect paylink-app:latest >/dev/null 2>&1; then
  docker tag paylink-app:latest paylink-app:previous
fi

docker compose build && docker compose up -d --remove-orphans

for i in $(seq 1 30); do
  if curl -fsS http://localhost:8000/health >/dev/null 2>&1; then
    echo "Deployment healthy after ${i} check(s)."
    exit 0
  fi
  sleep 2
done

echo "Health check failed: rolling back." >&2
./scripts/rollback.sh
exit 1
