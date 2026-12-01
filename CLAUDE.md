# CLAUDE.md

Contract-to-cash demo for AcmeCorp: data viewer, email collections agent, bank reconciliation.

## Commands

```
make up        # MongoDB 7 (single-node replica set) in Docker
make install   # uv sync + npm install
make backend   # FastAPI on :8000
make frontend  # Vite on :5173
make test      # pytest, vitest
make lint      # ruff, mypy --strict, oxlint, tsc
make seed      # reload /data
```

Back-end tests need MongoDB running; they use the `acme_test` database.

## Layout

- `backend/app/api/routes` HTTP only. No rules here.
- `backend/app/services` business rules.
- `backend/app/domain` pure code, no I/O: money, dates, `matching/`, `agent/`.
- `backend/app/repositories` the only place that imports pymongo.
- `backend/app/integrations` SMTP, IMAP, LLM providers.
- `frontend/src/api` the only code that calls the back end.
- `docs/` DESIGN.md is the reference; DECISIONS.md records every judgement call.

## Rules

- Money is `Decimal`, stored as Decimal128, sent as decimal strings. Never float.
- Dates are timezone-aware. "Today" is Asia/Kolkata; `APP_TODAY` overrides it.
- Overdue is computed, never stored. `balance_due = total − amount_paid − tds_deducted`.
- The LLM classifies only. Every figure in an email comes from a template and passes `validate_draft`.
- The matcher is deterministic and never calls an LLM. A wrong match costs more than a miss.
- Nothing is applied to an invoice without an explicit approval.
- Mail is never sent to `example.com` addresses. Secrets live only in `.env`.
- A new judgement call gets a row in `docs/DECISIONS.md`.
