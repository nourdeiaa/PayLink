# Local deployment and rollback rehearsal

**Date:** 17 December 2026 · **Machine:** a team laptop, Windows 11, Docker Desktop 29.9.3, Git Bash · **Code:** the
repository on `main`-equivalent code (the rehearsal committed nothing; the one deliberate change was removed afterwards).

The brief asks the pipeline to deploy the full stack locally, run a health check, and document a rollback step (section 4,
item 6). `scripts/deploy.sh` does the deployment and calls `scripts/rollback.sh` when the health check fails. This page
records the rehearsal of both paths, so the rollback is a rehearsed behaviour and not only a script in the repository.

## What the two scripts do

`scripts/deploy.sh` tags the running application image as `paylink-app:previous`, runs `docker compose build` and
`docker compose up -d`, then polls `http://localhost:8000/health` up to 30 times at 2-second intervals. If the check never
passes it prints `Health check failed: rolling back.` and calls `scripts/rollback.sh`, which retags `:previous` as
`:latest`, recreates the `app` and `worker` containers from it, polls the health check again and prints `Rollback healthy.`

## Rehearsal 1: the healthy deployment

The deployment was started the way `scripts/deploy.sh` starts it (`docker compose build`, then `docker compose up`). All
six containers came up healthy (database, the three mock billers, the API and the worker), and the script's health check
passed on its first attempt:

```
Deployment healthy after 1 check(s).
```

## Rehearsal 2: a failing deployment and the automatic rollback

To make the new image unhealthy without touching the deployment scripts, one line was appended to `app/main.py`:

```python
raise SystemExit(1)
```

The deployment was then run again. The image built, but the container could not start, which is exactly the case the
rollback exists for:

```
Container paylink-app Error dependency app failed to...
dependency failed to start: container paylink-app is unhealthy
Health check failed: rolling back.
...
Rollback healthy.
```

The deploy script reported the failure, called `scripts/rollback.sh`, and the previous image came back: `docker compose ps`
then showed the application container `Healthy` and the worker `Started`, and the script finished with
`Rollback healthy.`

The deliberate change was removed afterwards:

```
git restore app/main.py
```

## What this proves, and what it does not

**Proves:** the local Compose deployment starts the whole stack and passes the health check; the `:previous` image tag
that the rollback depends on is created by the deploy script; a container that fails to become healthy triggers the
automatic rollback; and the rollback returns the stack to a healthy state and says so.

**Does not prove:** that the pipeline's `deploy` job on GitHub takes the rollback path. That job runs the same scripts on
a GitHub-hosted `ubuntu-latest` runner, and in the recorded green run
(https://github.com/nourdeiaa/PayLink/actions/runs/50085308466) it took the healthy path. The rehearsal above was run by
hand on a laptop with Docker Desktop, so the terminal output is from that machine, not from CI.

**Also not claimed:** anything about throughput or latency. The load test is separate and is reported in section 7 of the
report.

## Repeating it

1. On a machine with Docker: `docker compose build` then `docker compose up` (or `bash scripts/deploy.sh`).
2. Confirm the health check passes and that `docker image ls paylink-app` shows `latest` and `previous`.
3. Append `raise SystemExit(1)` to `app/main.py` and run `bash scripts/deploy.sh` again. It should end with
   `Health check failed: rolling back.` and then `Rollback healthy.`
4. `git restore app/main.py` and redeploy.
