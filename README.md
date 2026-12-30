# Trinetra — Heritage Fact & Tradition Checker

Trinetra helps visitors and tour guides tell archival/epigraphic evidence apart from oral tradition — without ever calling a tradition "fake." Every verdict shows **`Auto-checked, not human reviewed`**.

## Users & Flows
1. **Visitor (main user — no sign-in required)**
   - Opens straight to the **Visitor query box** (`POST /public/check`).
   - Checks any heritage, history, or local tradition claim and receives a simple label + source excerpt + 3 neutral follow-up questions.
   - Can open a guide's **shared script link** (`/?share=<token>`, `GET /public/scripts/{token}`).
   - Optional **"Near me"** button (`POST /public/near-me`) runs **only on tap**, asks for confirmation, and **never stores coordinates**.
2. **Guide (secondary feature — sign-in)**
   - Pastes a tour script (`POST /guide/check-script`), inspects labels & sources, edits & accepts rewrites, exports (`Markdown` / `txt` / `json`), and creates shareable read-only visitor links (`POST /guide/scripts/{id}/share`).

## Simple Labels
- **Has proof** (`documented`) — an archival or archaeological excerpt states it as fact.
- **People's story** (`local_tradition`) — an excerpt records it as legend, belief, or oral account (including a gazetteer passage saying *"it is said that..."*). Folklore can never produce **Has proof**.
- **Records say different** (`conflicts_with_record`) — an archival or archaeological excerpt contradicts it.
- **We don't know** (`unverified`) — default fallback with explicit reason (`no_evidence`, `search_failure`, `quota_error`, `quote_not_found`, `mismatch`, `out_of_scope`, `llm_failure`). Does not mean false.

## Approved Sources (Searched Exclusively)
- **Inscriptions & archaeology:** `bharatshri.asi.gov.in`, `whc.unesco.org`
- **Archives & history:** `abhilekh-patal.in`, `indianculture.gov.in`, `archive.org` (direct official JSON API)
- **Oral tradition (never `Has proof`):** `sacred-texts.com`, `ignca.gov.in`

See [PHASE0_DOMAIN_AUDIT.md](file:///d:/trinetra/docs/PHASE0_DOMAIN_AUDIT.md) for live reachability, `robots.txt`, WAF gates, and terms.

## Key Files
- `backend/app/pipeline/` — swappable `SearchAdapter` (`ArchiveOrgSearchAdapter`), `LLMAdapter` (`OpenAICompatLLMAdapter`), `retry_on_429`, `TTLCache`, passage-level oral-tradition check, follow-ups, ephemeral `Near me`.
- `backend/app/engine/` — sentence/claim splitter, normalization, date/number/name comparison, fixed-template rewrites.
- `frontend/src/components/` — `VisitorQueryScreen`, `SharedScriptView`, `ScriptCheckerScreen`, `ExportScreen`, `SignInScreen`, `LabelBadge`.
- `supabase/migrations/0001..0005` — schema, domains, sources registry, share tokens, `verdict_cache` table + RLS.
- `data/manifest.json` & `scripts/verify_manifest.py` — SHA-256 manifest verified in CI.
- `eval/run_eval.py` & `data/eval/real_sentences_template.csv` — evaluation runner.

## Quickstart (Local)
```powershell
# 1. Copy env template (never commit .env)
copy .env.example .env

# 2. Backend (Windows)
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\pytest -v
$env:APP_ENV="development"; $env:LOCAL_DEMO_MODE="true"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** (Visitor query box, no sign-in).

## Evaluation & Release Gate
> **Status: `NOT MET`** — 0 real human-labelled statements exist yet. Target: **0 false `Has proof` verdicts on 200 real statements.** Do not invent the labels; populate [real_sentences_template.csv](file:///d:/trinetra/data/eval/real_sentences_template.csv) and run:
```powershell
backend\.venv\Scripts\python.exe eval\run_eval.py --eval-csv data\eval\real_sentences_template.csv --records-csv <real_records.csv> --require-gate
```

## Production Checklist
See [DEPLOYMENT.md](file:///d:/trinetra/docs/DEPLOYMENT.md). Never commit `.env` or secrets. Never enable `LOCAL_DEMO_MODE=true` in production (hard-blocked when `APP_ENV=production`).
