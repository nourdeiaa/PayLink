# Deployment comparison: local Compose vs a cloud VM vs a managed container service

PayLink is a stateless API image, a worker image built from the same code, a PostgreSQL database and (for the demo)
three mock billers. Costs below are **order-of-magnitude planning figures, to be checked against the provider's
current price calculator** before any decision; they are not quotes.

| | A. Local (Docker Compose on a team laptop or self-hosted runner) | B. Cloud virtual machine (e.g. one 2-4 vCPU VM running Compose) | C. Managed container service (e.g. AWS ECS/Fargate, Google Cloud Run, Azure Container Apps) with managed PostgreSQL |
|---|---|---|---|
| What runs where | Everything on one machine: `docker compose up` | Same Compose file on a rented VM | API and worker as services, database as a managed instance |
| Cost | Hardware you already own; no cloud bill | Low and predictable: a small VM, tens of USD per month | Highest: container compute + managed database + load balancer, roughly 2-5x the VM option |
| Scaling | Vertical only (more cores); `WEB_CONCURRENCY` | Vertical; horizontal needs manual work | **Horizontal and automatic** (more API tasks); database scales vertically or with replicas |
| Availability | Single machine, no redundancy | Single VM; reboots and maintenance cause downtime | Multi-zone, health checks, rolling deploys, managed backups |
| Risk | Laptop sleeps or leaves the network; no backups; secrets in env files | Unpatched OS, manual backups, one admin | Vendor lock-in, cost surprises, more configuration to learn |
| Deploy and rollback | `scripts/deploy.sh` / `rollback.sh` (image tags `latest`/`previous`) | Same scripts over SSH | Built in: rolling update and rollback to the previous revision |
| Fits the project when | Course demo, development, CI deployment target | A small pilot with real users | The "busiest day of the month" requirement (many concurrent payments, high availability) |

## Recommendation
Use **A** for the course (it is what the pipeline deploys to). For a real launch, **C** with a managed PostgreSQL,
because the two requirements that matter most for a payment company are availability and the ability to scale the API on
peak days; the application is already stateless and configured through environment variables, so nothing in the code must change.
Before that, **B** is a reasonable first pilot if the team accepts manual operations.

## What would change for B or C
* Secrets from a secret manager instead of compose environment values (`DATABASE_URL`, `ELECTROCO_SECRET`).
* Real billers instead of mocks; real authentication in place of the simulated headers.
* Backups and point-in-time recovery for the database; the ledger is the system of record.
* Run migrations as a one-off job before rolling out new API tasks (they are additive, so the previous version keeps working).
