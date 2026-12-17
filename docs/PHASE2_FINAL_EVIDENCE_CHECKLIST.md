# Phase 2 final evidence checklist

Use this before creating the `final` tag. A source file existing is not evidence that the requirement has passed.

## Run and test
- [ ] Install `requirements-dev.txt`.
- [ ] Start PostgreSQL and apply `alembic upgrade head` from an empty database.
- [ ] Run `pytest --cov --cov-report=term --cov-report=xml --cov-fail-under=70`.
- [ ] Run `ruff check .`.
- [ ] Run `docker compose down -v` followed by `docker compose up --build`.
- [ ] Run `python tools/smoke.py`.
- [ ] Verify Swagger/OpenAPI and the actual number of operations.
- [ ] Run all eight hard-case tests.

## Git evidence
- [ ] For three features, capture genuine failing-test, implementation and refactor commits.
- [ ] Record the actual hashes and include them in the report.
- [ ] Create the `before-electroco-v2` tag at the genuine v1 baseline.
- [ ] Record `git diff --stat before-electroco-v2..HEAD -- app/`.
- [ ] Have a teammate review every PR.
- [ ] Protect `main` and ensure the instructor/TAs have repository access.

## Operations evidence
- [ ] Configure the self-hosted runner used by the deploy job.
- [ ] Push to `main` and retain the green workflow run.
- [ ] Verify the deployed API health check.
- [ ] Rehearse rollback and retain actual output.
- [ ] Run `python tools/loadtest.py --rate 100 --seconds 60`.
- [ ] Record actual throughput, errors, latency, CPU/RAM and whether 100 payments/sec was achieved.

## Documentation and submission
- [ ] Validate at least five newly added AI-assisted pattern reviews against source and tests; correct any inaccurate critique.
- [ ] Retrieve actual pre-refactoring code for each selected pattern from Git history; do not use illustrative snippets as historical evidence.
- [ ] Ensure the final report distinguishes the newly generated ChatGPT audit reviews from earlier student AI interactions.
- [ ] Add at least five real Phase 2 prompt-log entries, including five genuinely fixed/rejected suggestions.
- [ ] Replace every `[TEAM TO FILL]` in `docs/report/report.md`.
- [ ] Rebuild the PDF with `python tools/build_report.py` and verify it is no more than 15 pages.
- [ ] Record the actual 8-minute demo video (bill payment, failed payment/refund, pipeline deployment).
- [ ] Verify README startup instructions from a clean clone.
- [ ] Create and push the `final` tag only after all evidence is ready.
