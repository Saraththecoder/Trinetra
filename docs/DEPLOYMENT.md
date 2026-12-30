# Trinetra — Deployment & Release Checklist

## 1. Release Gate Prerequisite (REQUIRED BEFORE PRODUCTION)
Do **not** deploy to production guides until:
1. A human curator/auditor populates a real, non-fixture evaluation set (`>= 200` sentences) matching the schema in [real_sentences_template.csv](file:///d:/trinetra/data/eval/real_sentences_template.csv).
2. Real reviewed records have been imported via CSV (`licence`, `source_url`/`archive_ref`, `excerpt`, `sha256`, `reviewer` verified) and approved by an `auditor`.
3. Running the gate check exits `0`:
   ```bash
   python eval/run_eval.py \
     --eval-csv data/eval/real_sentences.csv \
     --records-csv data/records/reviewed_records.csv \
     --require-gate \
     --json-out eval/release_report.json
   ```
   Requirement: **0 false `Documented` verdicts on >= 200 real sentences**.

**Current status: `NOT MET`.**

## 2. Database & Auth (Supabase)
1. Create a Supabase project (keep credentials in your secret manager, never in git).
2. Run all migrations in order:
   - [0001_initial_schema.sql](file:///d:/trinetra/supabase/migrations/0001_initial_schema.sql)
   - [0002_source_domains.sql](file:///d:/trinetra/supabase/migrations/0002_source_domains.sql)
   - [0003_sources_table.sql](file:///d:/trinetra/supabase/migrations/0003_sources_table.sql)
   - [0004_share_links.sql](file:///d:/trinetra/supabase/migrations/0004_share_links.sql)
   - [0005_verdict_cache.sql](file:///d:/trinetra/supabase/migrations/0005_verdict_cache.sql)
3. **Do NOT run `supabase/seed_fixtures.sql` in production.** Set `app.env = 'production'` so RLS and seed guards block `is_fixture = true`.
4. Never set `LOCAL_DEMO_MODE=true` in production (startup fails closed when `APP_ENV=production`).

## 3. Backend (FastAPI)
Configure environment variables from [.env.example](file:///d:/trinetra/.env.example):
- `APP_ENV=production` (hard-blocks `is_fixture=true` across queries, imports, and exports)
- `CORS_ORIGINS=https://your-frontend-origin`
- `DATABASE_URL=...`
- `SUPABASE_URL=...`
- `SUPABASE_JWT_SECRET=...` (if using HS256; omit if using JWKS RS256/ES256 only)
- Limits: `MAX_SCRIPT_CHARS`, `MAX_CSV_BYTES`, `MAX_CSV_ROWS`, `RATE_LIMIT_PER_MINUTE`, `REQUEST_TIMEOUT_SECONDS`
- Optional LLM: leave `LIVE_LLM_ENABLED=false` until evaluation justifies enabling it. If enabled, set `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_TIMEOUT_SECONDS`.

Notes:
- Swap the in-memory sliding-window rate limiter in `backend/app/main.py` for Redis before scaling beyond 1 worker/replica.
- Health probes: liveness `GET /health`, readiness `GET /health/ready` (verifies DB + `data/manifest.json` SHA-256 hashes).

## 4. Frontend (React + Vite)
Set public build-time env vars only (never expose `SUPABASE_SERVICE_ROLE_KEY` or `LLM_API_KEY`):
- `VITE_APP_ENV=production`
- `VITE_API_BASE_URL=https://your-api-origin`
- `VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co`
- `VITE_SUPABASE_ANON_KEY=...`

Build: `cd frontend && npm ci && npm run build` (serve `frontend/dist` as static assets over HTTPS).

## 5. Hash Manifest & Adding Real Records
1. Keep real source CSVs tracked in `data/manifest.json` with SHA-256 digests (`python scripts/verify_manifest.py --update`, commit both the CSV and `data/manifest.json`).
2. Import CSV as an `auditor` via the **Records** screen or `POST /records/import`.
3. Verify `manifest_verified: true`, inspect any row validation errors, then explicitly approve each record (`draft` -> `reviewed`). Every change is written to append-only `record_history`.

## 6. Deferred: `pgvector`
Trinetra ships with Postgres full-text search (`tsvector` + GIN) first. Add `pgvector` only if the real `>= 200` sentence evaluation shows FTS recall gaps that cannot be fixed by approved aliases.
