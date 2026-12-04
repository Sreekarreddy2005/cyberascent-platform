# CLAUDE.md — CyberAscent platform

The AI marketing platform for cyberascent.com: approval portal, job engine, model gateway, knowledge base,
analytics. The website itself lives in the separate `cyberascent-site` repository (`~/Projects/cyberascent`);
its `CLAUDE.md` holds the client context, the authorisation boundary and the website rules. **Read both.**

**Keep this file current.** Every change to code, schema, setup or a decision is recorded here
(*Work log* and wherever else it applies) in the same piece of work.

## Hard rules (from the project; never relax them)

1. **No prices, ever.** No agent, prompt, template or message may state a price, fee, discount or payment
   term. `app/compliance.py` blocks them on every content version; the knowledge loader refuses rows with them.
2. **Nothing publishes without human approval.** Approval binds to the exact version (id + SHA-256).
   Editing creates a new version and returns the item to pending. The publish job re-checks the approval
   inside its own transaction. Only `marketing_owner` decides.
3. **Every write is idempotent.** Jobs have unique business keys; publishing uses `external_ref`.
4. **Never commit secrets.** `.env` and `secrets/` are ignored. The Google key is
   `secrets/google-service-account.json`. If a secret is committed: say so, purge history, rotate.
5. **No production or paid infrastructure** without the client's written approval. Runs locally until
   hosting is decided (decision D1).
6. **Ask before adding dependencies.** Approved list is `pyproject.toml`. Charts are hand-written SVG
   (`app/web/static/charts.js`), no chart library.
7. **Only cyberascent.com.** The GA4 property is 535352480 (`G-ENJ51X9R99`); Search Console must be the
   main property (`sc-domain:cyberascent.com` or `https://www.cyberascent.com/`), never a subdomain funnel.
   Keep the client's GA4 property and settings as they are (client instruction, 4 Dec 2026).

## Stack

Python 3.12 · FastAPI + Jinja (server-rendered, no build step) · PostgreSQL 17 (also the job queue) ·
Docker Compose (`db`, `migrate`, `web`, `worker`) · Ollama for free local open-weight models in development.

```
app/
  config.py        settings (env vars, prefix CA_)
  models.py        all tables; changes need an Alembic migration (migrations/versions)
  security.py      argon2id passwords, TOTP 2FA (no code reuse), server-side sessions, lockout
  permissions.py   the permission matrix — one place
  audit.py         append-only audit trail (DB trigger rejects UPDATE/DELETE)
  compliance.py    the guard: prices, banned claims, catalogue loaded
  approvals.py     versions, approve/reject/reopen/batch, re-check
  jobs/            queue (SKIP LOCKED, leases, backoff, dead letter, replay), worker, handlers
  gateway/         model gateway: providers, metering, monthly caps (alert, hard stop)
  knowledge/       CSV loaders for courses, claims, brand
  baseline/        Search Console + GA4 read-only capture, tracking-gap check
  analytics.py     dashboard read model (range vs previous range)
  web/             FastAPI app, templates, static (app.css, charts.js, app.js)
  cli.py           operator commands
tests/             pytest against a real PostgreSQL (ca_platform_test)
```

## Roles (HLD §9.5)

`admin` (configuration, users, jobs, caps; does not decide content) · `marketing_owner` (decides content,
no lead contact details) · `sales` (leads with contact details) · `executive` (aggregates only) ·
`delivery_support` (time-boxed 14 days, audited). Matrix: `app/permissions.py`, proven by `tests/test_web.py`.

## Run it

```bash
cp .env.example .env                       # once
docker compose up -d --build               # db, migrations, portal on http://localhost:8000, worker
docker compose exec web python -m app.cli create-user you@example.com "Your Name" admin
docker compose exec web python -m app.cli baseline all     # queue Search Console + GA4 capture
uv run pytest                              # needs the db container running
```

Local development without containers for web/worker: `uv sync`, `docker compose up -d db`,
`uv run alembic upgrade head`, `uv run uvicorn app.web.main:app --reload`, `uv run python -m app.jobs.worker`.

## Known conditions

| Item | State |
|---|---|
| Search Console | The service account was added to `ai-ba.cyberascent.com` only. Must be added to the main property; until then the GSC baseline job dead-letters with that reason and the Search page shows "one source unavailable" |
| GA4 history | Data from 30 Apr 2026 (≈4.8k sessions, 99.9% www.cyberascent.com). Comparisons reaching before that are marked partial |
| Tracking gap | Receiving: page_view, form_start, form_submit. Missing: course_view, intent_click, blog_read (added by the tracking snippet, Wave 3). Key events set: close_convert_lead, qualify_lead, purchase — none fired in the period |
| TOTP secrets | Stored in plain text in the database. Encrypt at rest before production (needs a key-management decision) |
| Knowledge base | Empty until the client's files arrive (due 5 Dec). Until then no content can pass its checks — by design |
| Connectors | None yet. Approved items are "held"; blog publisher arrives in Wave 2, social in Wave 4 |

## Work log

**4 Dec 2026 — Wave 1 foundation**
- Repo created (private). Schema (15 tables, append-only triggers on audit_log and approvals, frozen
  content in content_versions), migrations tested up/down/up.
- Portal: sign-in with mandatory TOTP enrolment, lockout, CSRF on every form, CSP and security headers,
  role-based pages, approval queue per the client wireframe (rules checked, why proposed, approve / edit
  → re-check / reject with reason / reopen / batch approve of passing items), knowledge base upload,
  jobs view with replay, AI usage & spend with caps and alerts, audit log, users and permission matrix.
- Dashboards with real GA4 data: overview (tiles vs previous period, visits trend with crosshair tooltip and
  table view, channels, funnel, top pages, tracking-plan check) and search visibility (ready for GSC).
- Job engine, model gateway (Ollama qwen2.5 locally, fake provider for tests), knowledge loaders,
  baseline capture (GA4 working; GSC waiting for access).
- 47 tests pass (approvals binding, job guarantees incl. concurrent claim, caps, price guard, append-only,
  2FA, every page × every role, CSRF, lockout, headers).
- Bugs found and fixed while testing: route parameter clash (`status`), DB commit racing the next request
  after a redirect, chart JSON HTML-escaped. Dropped two approved libraries as unnecessary
  (`itsdangerous`, `google-analytics-data`).
