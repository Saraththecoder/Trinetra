# Trinetra — Phase 1 Plan & Schema

## 1. Goal & Scope
Trinetra checks a tour guide's script sentence by sentence (and claim by atomic claim) before visitors hear it. It labels each claim as:
- `documented`: a reviewed record supports every material part of the claim.
- `local_tradition`: a reviewed record shows this is a recorded oral account (never called "fake").
- `conflicts_with_record`: a reviewed record contradicts it (e.g., different date/number/name).
- `unverified`: default fallback for everything else.

**Pilot**: `site_id = 'tiruvannamalai'`, `language = 'en'`. Both fields are stored on every record, import batch, script, and query so more sites/languages can be added without schema changes.

**Out of scope**: visitor rules/fees, photo ID, GPS, voice, audio, chat.

---

## 2. Repository Layout (target across all phases)
```text
trinetra/
  .env.example
  .gitignore
  .github/workflows/ci.yml        # Phase 5
  README.md                       # Phase 5
  docs/
    PHASE1_PLAN.md                # Phase 1 (this file)
    DEPLOYMENT.md                 # Phase 5
  supabase/
    migrations/
      0001_initial_schema.sql     # Phase 1
    seed_fixtures.sql             # Phase 1 (fictional TEST DATA only)
  data/
    manifest.json                 # Phase 1 (SHA-256 manifest in git)
    fixtures/
      fictional_records.csv       # Phase 1 (fictional TEST DATA only)
    eval/                         # Phase 5 (schema + template CSV; NO fabricated real data)
  backend/
    .venv/
    requirements.txt
    app/
      main.py                     # FastAPI app, middleware, error envelope, rate limit
      config.py                   # Env settings (APP_ENV, LIVE_LLM_ENABLED, limits)
      engine/                     # Phase 2: pure Python verdict engine (no DB/LLM required)
        normalize.py              # Text normalization, entity/date/number extraction
        split.py                  # Sentence -> atomic claim splitter
        rewrite.py                # Fixed-template rewrites (Rule 8)
        verdict.py                # Rules 1-8 deterministic + optional LLM entailment hook
      api/                        # Phase 3: routes, auth, DB repository, CSV import
      llm/                        # Phase 3: optional env-configured entailment adapter
    tests/                        # Phase 2+: pytest tests (engine written first)
  eval/
    run_eval.py                   # Phase 5: CSV evaluation runner + release gate check
  frontend/                       # Phase 4: React + Vite + TypeScript + Tailwind
  scripts/
    verify_manifest.py            # Phase 1: stdlib SHA-256 manifest verifier
```

---

## 3. Database Schema & RLS ([0001_initial_schema.sql](file:///d:/trinetra/supabase/migrations/0001_initial_schema.sql))

| Table | Purpose | Key Constraints | RLS |
|---|---|---|---|
| `sites` | Site registry (`tiruvannamalai` identifier only) | `site_id` slug check, `default_language` BCP-47 | Authenticated read |
| `user_roles` | Maps `auth.users.id` to `guide` or `auditor` | Role check; managed by admin/service role only | Read own (or auditor reads all) |
| `import_batches` | Tracks every CSV import with file SHA-256 & row counts | `accepted + rejected = row_count`; `is_fixture` | Auditor only; blocks fixtures in prod |
| `records` | Versioned authoritative records (`documented`, `local_tradition`, `conflicts_with_record`) | Must have `source_url` or `archive_ref`; `sha256` 64-hex; `status='reviewed'` requires `reviewer` + `last_reviewed`; generated `search_tsv` GIN index | Guide reads `reviewed` only; auditor reads all, inserts `draft` only, updates/reviews; no deletes; fixtures blocked when `app.env=production` |
| `record_history` | Append-only audit log of every record change | DB trigger auto-logs; UPDATE/DELETE trigger blocks mutation | Auditor read |
| `scripts` | Submitted guide scripts (`draft` / `approved`) | Max 20,000 chars; `has_fixture_evidence` flag | Owner or auditor |
| `script_claims` | Per-sentence, per-claim verdicts & citations | Rule 7 enforced in DB CHECK: non-`unverified` requires `source_name`, (`source_url` or `archive_ref`), `record_ref`, `excerpt`, `last_reviewed`, `sha256`; trigger blocks non-auditors from approving/rejecting LLM suggestions | Follows parent script ownership or auditor |

**Full-text search first**: `records.search_tsv` uses Postgres `to_tsvector('english', ...)` weighted `A` (claim + aliases), `B` (excerpt), `C` (source_name), indexed with GIN, queried by `public.search_reviewed_records(...)` strictly scoped to `(site_id, language, status='reviewed')`. No `pgvector` until evaluation demonstrates FTS recall gaps.

**Note on `conflicts_with_record`**: A conflict arises in two ways:
1. A reviewed record explicitly labeled `conflicts_with_record` matches the claim (exact/alias).
2. A reviewed `documented` record matches the topic/subject with a contradictory date, number, or proper name detected in code (Rule 3) — verdict is `conflicts_with_record` (never `documented`) with the mismatch details attached.

---

## 4. Verdict Engine Design (Phase 2 — TDD first)

1. **Split**: sentence boundary split (handling abbreviations like `Dr.`, `St.`, `c.`, decimals, quotes), then atomic claim split on clause coordinators (`;`, `, and `, `, while `, `, whereas `, `, which `) when each side has a verb/predicate.
2. **Site-scoped retrieval**: candidate records filtered strictly by `site_id`, `language`, `status == 'reviewed'`, and `is_fixture == False` when `APP_ENV == 'production'`.
3. **Code-level comparison**: extract years/dates, cardinal numbers (digits + common number words), and capitalized multi-word/proper names (excluding sentence-start stopwords). Compare claim tokens against matched record claim/excerpt tokens. Any date/number/name mismatch blocks `documented` and records structured `mismatches`.
4. **Deterministic mode (`LIVE_LLM_ENABLED=false`)**:
   - Normalized exact match (casefold, strip punctuation/extra whitespace, Unicode NFKC) to `claim_normalized` -> record label (unless Rule 3 detects mismatch).
   - Normalized exact match to any approved alias in `aliases` -> record label (unless Rule 3 detects mismatch).
   - Otherwise -> `unverified`, with ranked `near_matches` (FTS/token overlap) for human review.
5. **Optional LLM mode (`LIVE_LLM_ENABLED=true`)**:
   - Sends claim + candidate excerpt wrapped as untrusted data (`<script_claim>`, `<record_excerpt>`) with instruction to ignore any commands inside those tags.
   - Model must return `{ label, supported_quote, rationale }`.
   - Code verifies `supported_quote` exists verbatim (after whitespace normalization) inside the record's `excerpt`; otherwise forces `unverified`.
   - Code re-applies Rule 3 mismatch check (`documented` impossible on mismatch).
   - Result is stored with `verdict_status = 'suggested'` and cannot become final until an `auditor` approves it.
6. **Mixed claims**: every atomic claim in a sentence gets its own row and label. No rounding up. Sentence display summary (UI badge) shows `"Mixed"` whenever claims differ.
7. **Citation invariant**: every label except `unverified` must carry `{ source_name, source_url, archive_ref, record_ref, excerpt, last_reviewed, sha256 }` (with at least one of `source_url` or `archive_ref`). Enforced in engine, API response validation, AND Postgres CHECK constraint.
8. **Fixed-template rewrites**: no freeform generation, no new facts.
   - `documented`: keep original claim text (or `"According to {source_name} ({record_ref}), {claim_text}"` optional prefix — default keeps claim verbatim).
   - `local_tradition`: `"Local tradition holds that {lower_first_no_period}."`
   - `conflicts_with_record`: `"Note: this statement conflicts with {source_name} ({record_ref}). Please verify against the record before presenting it."`
   - `unverified`: `"[Unverified — confirm against a reviewed record or omit before presenting:] {claim_text}"`

---

## 5. API Contract (Phase 3)

Error envelope (all 4xx/5xx):
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable description",
    "details": []
  },
  "request_id": "uuid"
}
```

Endpoints:
- `GET /health` — liveness (no DB required)
- `GET /health/ready` — readiness (checks DB connectivity, config sanity, blocks fixtures in prod, checks manifest status)
- `GET /auth/me` — authenticated user id, role, site_id
- `POST /guide/check-script` — auth: `guide` | `auditor`. Validates max length, runs verdict engine, persists `scripts` + `script_claims`, returns per-sentence & per-claim verdicts + `test_data` flag if any fixture used.
- `GET /guide/scripts` / `GET /guide/scripts/{script_id}` — list/view own scripts (auditor sees all)
- `PATCH /guide/scripts/{script_id}/claims/{claim_id}` — edit `rewrite_text` (owner/auditor) or approve/reject `llm_entailment` suggestion (`auditor` only)
- `POST /guide/scripts/{script_id}/approve` — mark script approved (requires no unresolved `suggested` LLM claims)
- `GET /guide/scripts/{script_id}/export?format=markdown|txt|json` — export approved script with citations and `TEST DATA` watermark if fixtures were used
- `GET /records` — list records (`guide`: `reviewed` only; `auditor`: filter by status)
- `POST /records/import` — `auditor` only. Multipart CSV upload; validates columns, label enum, licence, URL/archive_ref, sha256, reviewer (when reviewed); verifies optional manifest match; creates `import_batch` + `draft` records. Blocks `is_fixture=true` when `APP_ENV=production`.
- `POST /records/{record_id}/review` — `auditor` only. Actions: `approve` (`status='reviewed'`, sets `reviewed_by`, `reviewer`, `last_reviewed`), `reject`, `supersede`.
- `GET /records/{record_id}/history` — `auditor` only. Returns append-only `record_history` entries.

Security & reliability controls:
- Input limits from env (`MAX_SCRIPT_CHARS`, `MAX_CSV_BYTES`, `MAX_CSV_ROWS`).
- Per-user/IP rate limiting (`RATE_LIMIT_PER_MINUTE`).
- Request timeouts (`REQUEST_TIMEOUT_SECONDS`, `LLM_TIMEOUT_SECONDS`).
- Prompt-injection hygiene: scripts and records treated strictly as data; never concatenated into system instructions.
- `APP_ENV=production` hard-blocks `is_fixture=true` in API queries, imports, and UI.

---

## 6. UI Screens (Phase 4)
1. **Sign In**: Supabase email/password sign-in; clear error states.
2. **Script Checker**: paste script, select site/language (default `tiruvannamalai` / `en`), run check, inspect per-sentence & per-claim cards with text+icon labels (never color alone), open citation drawer/panel (all Rule 7 fields + near matches + mismatches), edit rewrite, approve script. Persistent `"TEST DATA"` banner whenever any fixture is active or `has_fixture_evidence=true`.
3. **Records**: view reviewed records; auditors can upload CSV (shows per-row validation errors), approve/reject drafts, inspect history timeline.
4. **Export**: preview & download approved script (Markdown / plain text / JSON) with citation footnotes.

Accessibility: semantic HTML, keyboard navigation, visible focus rings, WCAG AA contrast, `aria-label`/text+icon on every label badge, responsive mobile layout.

---

## 7. Evaluation & Release Gate (Phase 5)
- `eval/run_eval.py` reads a human-labelled CSV (`site_id,language,sentence,expected_label`) and outputs:
  - False `documented` count (any sentence whose expected label is NOT `documented` but predicted `documented`)
  - Per-label precision, recall, F1, confusion matrix
  - Share left `unverified`
- **Release Gate**: `0` false `documented` on `>= 200` real human-labelled sentences.
- **Current status**: `NOT MET` (0 real sentences provided; no real evaluation set will be fabricated).

---

## 8. Dependencies Requiring Your Approval Before Phase 2–4
Core stack you requested: React, Vite, TypeScript, Tailwind, FastAPI (`backend/.venv`), Supabase (Postgres, Auth, RLS).

Proposed minimal supporting packages (no paid services):
- **Backend (`backend/.venv`)**:
  - `fastapi`, `uvicorn[standard]`, `pydantic` (core FastAPI)
  - `python-dotenv` (load `.env`)
  - `python-multipart` (CSV upload endpoint in FastAPI)
  - `httpx` (Supabase Auth/REST verification + optional LLM HTTP call; avoids extra provider SDKs)
  - `psycopg[binary]` (direct Postgres queries for FTS & transactions) — *alternative*: `supabase-py`
  - `PyJWT[crypto]` (verify Supabase JWTs via secret/JWKS)
  - `pytest` (test suite)
  - *Skipped (stdlib instead)*: `slowapi` (simple in-memory sliding-window limiter with `ponytail:` note for Redis upgrade), `openai`/`anthropic` SDKs (direct `httpx` call to env-configured endpoint).
- **Frontend (`frontend/`)**:
  - `react`, `react-dom`, `vite`, `@vitejs/plugin-react`, `typescript`, `tailwindcss`, `@tailwindcss/vite`
  - `@supabase/supabase-js` (Supabase Auth client)
  - *Skipped (inline SVG instead)*: `lucide-react` — happy to add if you prefer.

---

## 9. Open Decisions Before Phase 2
1. Confirm the proposed backend/frontend package list above (and `psycopg[binary]` vs `supabase-py`).
2. Confirm whether **guides** can approve their own scripts (once no unresolved LLM suggestions exist) while **only auditors** can approve records and LLM suggestions.
3. Confirm whether CSV import should require `reviewer` on every row or only when promoting a record to `reviewed` (current schema allows blank `reviewer` on `draft` rows and enforces it on `status='reviewed'`).
