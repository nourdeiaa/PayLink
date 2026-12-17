# Phase 2 post-audit changes

This document records changes made after comparing the corrected project ZIP with the official Phase 2 brief.

## Code and configuration changes

1. **Email notifications**
   - Added optional `email` to customer registration (`POST /customers`) and the customer response schema.
   - Added `customers.email` as a nullable, unique 254-character field.
   - Added Alembic migration `0002_customer_email` after revision `0001`.
   - Added an EMAIL console provider and allowed channel in `app/modules/notifications/providers.py`.
   - Customers with an email address receive SMS, EMAIL and PUSH notifications. Customers without an email address continue to receive SMS and PUSH.
   - Email delivery uses the saved email address; SMS/PUSH continue to use the customer's phone contact.
   - Added tests for successful email notification and email-provider failure/retry ending in `UNDELIVERED`.
2. **CI push trigger**
   - CI now runs for pushes to all branches (`branches: ["**"]`).
   - The deploy job remains restricted to pushes on `main`.
3. **API documentation**
   - Corrected the source route-handler count from 38 to 36.
   - Documented optional customer email and the resulting email-notification behavior.
4. **Quality and pattern documentation**
   - Updated availability analysis to include email-provider failure.
   - Added pattern-specific AI-answer review checklists.
   - Added a Phase 2 prompt-log capture table for real interactions.
   - Added this post-audit change log and a final evidence checklist.

## Verification performed during this edit

- Python bytecode compilation passed for `app/`, `mock_billers/` and `tests/`.
- Static source inspection confirms 36 route handler functions in `app/api/routes.py`.
- Python bytecode compilation passed for `app/`, `mock_billers/` and `tests/`.
- `pytest -q` was attempted but collection/setup stopped because `psycopg` is not installed in this editing runtime; no test pass is claimed.
- `ruff check .` was attempted but Ruff is not installed in this editing runtime.
- PostgreSQL migration, Docker Compose, GitHub Actions, deployment/rollback and load-test execution were not performed in this editing runtime.

## Evidence that must come from the team

These items cannot truthfully be generated from a source ZIP:
- Actual TDD red/green/refactor commit hashes for three features.
- The real pre-ElectroCo-v2 tag and `git diff --stat` output.
- Actual Phase 2 AI prompts, answers, critiques and verdicts.
- Actual successful CI run and self-hosted deployment evidence.
- Actual rollback rehearsal output.
- Actual load-test output and machine specifications.
- The recorded 8-minute demo video.
- The real repository URL and final tag/commit.

Do not replace these with invented values or screenshots. Record them after running the project in the team's repository and environment.


## AI-assisted pattern review records added on 2026-12-16

- Added a newly generated, source-grounded AI review prompt, answer and critique to each of the seven pattern notes: State, Adapter, Factory, Strategy, Chain of Responsibility, Observer and Command.
- Added seven corresponding Phase 2 review rows to `docs/prompt-log.md`.
- Attributions explicitly identify ChatGPT (GPT-6) as the AI tool and identify the module owner who must validate the review.
- These are newly prepared audit/remediation records, not fabricated historical interactions or claims that a student personally sent the prompts earlier.
- The actual pre-refactoring code still must be retrieved from the team's Git history; illustrative snippets have not been misrepresented as historical source.
