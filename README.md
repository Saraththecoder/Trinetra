# Trinetra — Heritage, History & Local Tradition Verifier

> **Ask. Explore. Verify.**  
> Trinetra separates **documented historical records** from **oral traditions and local legends** — without ever calling a tradition *"fake"*. Every verdict is visibly marked **`Auto-checked, not human reviewed`**.

- **Live Web App (Vercel):** https://trinetra-beryl.vercel.app
- **Live API (Render):** https://trinetra-k016.onrender.com/health
- **Repository:** https://github.com/Saraththecoder/Trinetra

---

## Table of Contents
1. [Problem & Solution](#problem--solution)
2. [Verdict Labels](#verdict-labels)
3. [Source Policy (2-Tier Verification)](#source-policy-2-tier-verification)
4. [Tech Stack — What, Why & Benefits](#tech-stack--what-why--benefits)
5. [Pin-to-Pin End-to-End Workflow](#pin-to-pin-end-to-end-workflow)
6. [Core Concepts Used](#core-concepts-used)
7. [API Endpoints](#api-endpoints)
8. [Project Structure](#project-structure)
9. [Environment Variables](#environment-variables)
10. [Local Setup](#local-setup)
11. [Deployment (Render + Vercel)](#deployment-render--vercel)
12. [Testing & Evaluation Gate](#testing--evaluation-gate)

---

## Problem & Solution

Visitors at heritage sites often hear **inscriptions, archival history, and oral legends in the same voice**, with no way to tell them apart. At the same time, many visitors prefer speaking in their own language or cannot read dense archival English.

**Trinetra solves this by:**
1. Onboarding first-time and non-reading visitors with a **splash screen → 5-language picker → spoken 4-label intro video** (`English`, `தமிழ்`, `हिन्दी`, `తెలుగు`, `ಕನ್ನಡ`).
2. Supporting **both typing and voice input** (Sarvam AI `saaras:v4`) plus **spoken result playback** (Sarvam AI `bulbul:v4-flash`).
3. Checking every claim **exclusively against retrieved excerpts** — never answering from AI memory — and displaying **color + icon + simple text** labels alongside the verbatim quote, clickable URL, date checked, and SHA-256 hash.

---

## Verdict Labels

| Badge | Internal Code | Meaning |
|---|---|---|
| **Has proof** | `documented` | An **approved Tier 1** official, archival, or scholarly excerpt supports the claim directly, with matching years and numbers. |
| **People's story** | `local_tradition` | Recorded as legend, myth, belief, or oral account (including archival passages saying *"it is said that…"*). God, miracle, and supernatural claims **never** receive `Has proof`. |
| **Records say different** | `conflicts_with_record` | An excerpt about the same site and event contradicts the claim (e.g., claiming *"completed in 1003"* when the record says *"built between 1003 and 1010"*). |
| **From Wikipedia / Wikidata** | `secondary_reference` | Returned **only** in Tier 2 fallback when Tier 1 finds no evidence. Clearly marked as a **secondary encyclopedia reference — not primary proof**. Never marked green `Has proof`. |
| **We don't know** | `unverified` | Default fallback with explicit reason (`no_evidence`, `mismatch`, `quote_not_found`, `out_of_scope`). **Does not mean the claim is false.** |
| **Could not check right now** | `unverified` + error reason | Shown honestly for upstream failures (`quota_error`, `search_failure`, `llm_failure`) so outages are never disguised as `We don't know`. |

---

## Source Policy (2-Tier Verification)

### Tier 1 — 7 Approved Official Sources (Searched Exclusively First)
| Domain | Approved Host | Notes |
|---|---|---|
| **Inscriptions & Archaeology** | `bharatshri.asi.gov.in` | Bharat SHRI — Archaeological Survey of India |
| **Inscriptions & Archaeology** | `whc.unesco.org` | UNESCO World Heritage Centre |
| **Archives & History** | `abhilekh-patal.in` | Abhilekh Patal — National Archives of India |
| **Archives & History** | `indianculture.gov.in` | Indian Culture Portal |
| **Archives & History** | `archive.org` | Official JSON API; scholarly/library/gov items under `/details/<id>` only (`web.archive.org`, YouTube copies, web crawls, and random uploads are blocked) |
| **Oral Tradition & Heritage** | `ignca.gov.in` | Classified by **what the passage says**, not the website alone |
| **Oral Tradition & Heritage** | `sacred-texts.com` | **Always `People's story` only** (never `Has proof` or `Records say different`) |

### Discovery + Tier 2 Fallback (Wikipedia & Wikidata)
- **Option A — Discovery inside Tier 1:** `WikipediaDiscoveryAdapter` inspects Wikipedia external reference links (`extlinks`) and Wikidata properties (`P757` UNESCO ID, `P856` official URL) **solely to discover links on the 7 approved domains**. Wikipedia/Wikidata themselves are never cited in Tier 1.
- **Tier 2 — Fallback only on `no_evidence`:** If all 7 approved sources return no evidence (and the query is not `out_of_scope`), `WikipediaFallbackAdapter` fetches clean intro extracts from the official MediaWiki/Wikidata JSON APIs and runs the same quote/year/miracle checks — returning **`From Wikipedia` / `From Wikidata` (`secondary_reference`)**, never green `Has proof`.

---

## Tech Stack — What, Why & Benefits

| Layer | Technology | Why We Chose It | Key Benefits |
|---|---|---|---|
| **Frontend Framework** | **React 19 + TypeScript + Vite 6** | Fast dev feedback, strict typing across API responses & i18n dictionaries, minimal bundle overhead. | Instant HMR, compile-time safety across 5 languages, fast static production build (`~3–4s`). |
| **Styling & Typography** | **Tailwind CSS v4** + `Fraunces`, `Cormorant Garamond`, `Plus Jakarta Sans`, `Noto Sans` (Tamil, Devanagari, Telugu, Kannada) | Needed a responsive, museum-grade editorial parchment aesthetic that adapts from `320px` phones to `1440px+` laptops and renders Indic scripts sharply. | Zero runtime CSS overhead, consistent design tokens, accessible contrast, `prefers-reduced-motion` support. |
| **Voice Recording (Client)** | **Web Audio API (`encodeWav16kMono`)** | Browser `MediaRecorder` emits `audio/webm;codecs=opus` with inconsistent container headers that trigger HTTP `400` on strict STT APIs. | Zero dependencies, produces textbook **16 kHz mono 16-bit PCM `.wav`** on Chrome, Safari, Android, and iOS. |
| **Backend API** | **FastAPI (Python 3.12) + Pydantic v2 + Uvicorn** | Clean async/sync support, strict request validation, automatic OpenAPI docs, lightweight Docker image. | Built-in validation (`422`), structured JSON error envelopes with `request_id`, easy timeout/rate-limit middleware. |
| **HTTP Client** | **httpx** | Single modern HTTP library for sync & async requests with `MockTransport` for deterministic unit tests. | Shared retry/backoff logic (`429`, `502`, `503`, `504`), strict timeouts, zero flaky network tests. |
| **LLM Judge (Swappable)** | **OpenAI-compatible API (`OpenAICompatLLMAdapter`)** — currently Gemini (`gemini-2.5-flash` / `gemini-3.x`) | Decouples the app from any single AI vendor; provider, model, base URL, and API key all come from `.env`. | **One batched call per claim** across up to 5 English passages; fast, cheap, vendor-swappable in minutes. |
| **Search & Extraction** | **Tavily Search + Extract API**, **Internet Archive JSON API**, **Wikipedia & Wikidata MediaWiki APIs** | Direct scraping fails on Cloudflare/WAF portals (`whc.unesco.org`, `sacred-texts.com`). Official APIs + Tavily stay reliable within domain allowlists. | Domain-restricted search (`include_domains`), parallel execution, full-text `*_djvu.txt` reading for Archive.org, Wikimedia-compliant `User-Agent`. |
| **Voice AI (Indian Languages)** | **Sarvam AI** (`saaras:v4` STT & `bulbul:v4-flash` TTS) | Purpose-built for Indian languages (`en-IN`, `ta-IN`, `hi-IN`, `te-IN`, `kn-IN`) with code-mix resilience. | Accurate voice input & natural spoken explanations; API key stays **strictly server-side** via `/public/stt` and `/public/tts`. |
| **Persistence & Cache (Optional)** | **Supabase (Postgres, Auth, RLS, `0001..0005` migrations)** + local JSON cache (`saved_sources.json`, `saved_results.json`) + in-memory `TTLCache` | Core visitor verification works **without** a database today, while full Supabase schema & RLS are ready for future guide scripts/share links. | Zero-cost fast startup for visitor launch; clean upgrade path to multi-worker Postgres persistence and RLS. |
| **Media Assets** | **Nano Banana-generated images & 5-language intro videos** | Warm editorial heritage branding + spoken 4-label onboarding for non-reading visitors. | Edge-to-edge mobile `9:16` reels, lightweight static delivery with 1-year immutable caching headers. |
| **Deployment & CI** | **Render** (Docker `python:3.12-slim`) + **Vercel** (Static SPA) + **GitHub Actions CI** | Zero-ops auto-deploy on push to `main`, non-root container, strict CORS & security headers. | Instant preview/production rollouts, `/health` probe, immutable asset caching, SHA-256 manifest check in CI. |

---

## Pin-to-Pin End-to-End Workflow

```mermaid
flowchart TD
    A["1. Visitor Opens App"] --> B["2. Splash Screen (splashscreen.mp4, once/session)"]
    B --> C["3. Language Picker (EN / TA / HI / TE / KN)"]
    C --> D["4. Spoken 4-Label Intro Video (intro-<lang>.mp4)"]
    D --> E["5. Home Screen (UI switches to chosen language)"]

    E --> F{"Input Method"}
    F -- "Mic tap" --> G["Web Audio API encodes 16kHz mono WAV"]
    G --> H["POST /public/stt (Sarvam saaras:v4)"]
    H --> I["Transcript fills search bar"]
    F -- "Type / Quick Chip / Follow-up" --> I

    I --> J["POST /public/check { query, language }"]
    J --> K["Rate Limit + Request ID + 45s Timeout"]
    K --> L{"Non-English Input?"}
    L -- "Yes" --> M["LLM translates input -> English (for search only)"]
    L -- "No" --> N["Split into sentences & atomic claims"]
    M --> N

    N --> O["Scope Router (heritage/history vs logistics)"]
    O -- "Out of scope" --> U["We don't know (out_of_scope)"]
    O -- "In scope" --> P["Clean conversational filler words"]

    P --> Q{"Cache / saved_results.json hit?"}
    Q -- "Yes" --> V["Return Saved result + date"]
    Q -- "No" --> R{"saved_sources.json match?"}
    R -- "Yes" --> W["1 Batched Gemini Call + 4 Code Checks"]
    R -- "No" --> S["Parallel Tier 1 Search:\nTavily (6 domains) + Archive.org +\nWikipedia/Wikidata Discovery (approved links only)"]

    S --> T["Pick Best 5 English Passages"]
    T --> W

    W --> X{"4 Code Checks\n(a) Verbatim quote exists\n(b) Years & numbers (+ end-of-range)\n(c) God/miracle never Has proof\n(d) Approved host (sacred-texts = story only)"}
    X -- "Pass" --> Y["Tier 1 Verdict:\nHas proof / People's story /\nRecords say different"]
    X -- "no_evidence" --> Z["Tier 2 Fallback:\nWikipedia & Wikidata APIs"]

    Z --> Z1["Same Quote / Year / Miracle Checks"]
    Z1 -- "Match" --> Z2["From Wikipedia / Wikidata\n(secondary_reference, never Has proof)"]
    Z1 -- "No match" --> U

    Y --> AA["Optional: Auto-translate short summary\n(Original excerpt, URL & SHA-256 stay untouched)"]
    Z2 --> AA
    U --> AA
    V --> AA

    AA --> AB["Build 3 Location-Scoped Follow-Up Questions"]
    AB --> AC["Render Responsive Card (Mobile stacked / Laptop 2-col)"]
    AC --> AD["Optional: Tap 'Listen' -> POST /public/tts\n(Sarvam bulbul:v4-flash -> audio/wav)"]
```

### Step-by-Step Trace
1. **Onboarding (first visit):** `SplashScreen` plays once per session (muted autoplay safe + sound toggle + Skip) → `LanguageScreen` saves language to `localStorage` → `IntroVideoScreen` plays that language's 10s `9:16` spoken explainer video **with sound on** explaining the 4 colors and icons.
2. **Input capture:** Visitor either types a question, taps a chip/follow-up, or taps the **mic** button. Voice is recorded directly as clean **16 kHz mono WAV**, sent to `POST /public/stt` (Sarvam `saaras:v4`), transcribed, and automatically submitted.
3. **Request guarding:** `request_guard_middleware` assigns `X-Request-Id`, applies sliding-window rate limiting, and wraps the request with a `45s` timeout on `/public/check`, `/public/stt`, and `/public/tts`. `CORSMiddleware` wraps **all** responses (including `429`/`504`) so the browser never shows opaque `Failed to fetch` errors.
4. **Cross-lingual normalization (0 extra calls for English):** If the input or script is Tamil, Hindi, Telugu, or Kannada, the LLM translates the claim to English inside `<untrusted_text>` tags so English archives can match. The user's original text is preserved for display.
5. **Splitting & Scope check:** Sentences split cleanly (including `, so `, `, therefore `, `, thus ` for mixed belief + date sentences). Out-of-scope logistics (e.g., locker fees, ticket prices) stop immediately with `out_of_scope`.
6. **Conversational cleanup:** `clean_conversational_query()` strips casual prefixes/suffixes and filler words (`hey, hi, hello, bro, guide, tour, told, heard, really, is that true?`) deterministically in `0ms` so strict `AND` searches (`archive.org`, Wikipedia, Wikidata) find the actual site/monument.
7. **Saved results & saved sources first:** Checks `data/saved_results.json` (returns instant `Saved result (<date>)`), then `data/saved_sources.json` (checks real verbatim saved passages marked `Saved source (<date>)` before making live calls).
8. **Parallel Tier 1 live search:** Runs `TavilySearchAdapter` (6 approved domains in parallel), `ArchiveOrgSearchAdapter` (official JSON API + trusted scholarly/library/gov filter + `*_djvu.txt` reading), and `WikipediaDiscoveryAdapter` (follows `extlinks` + Wikidata `P757`/`P856` strictly to the 7 approved domains) concurrently.
9. **Passage ranking & single LLM call:** Strips markdown clutter, skips non-English passages (including Latin-script stopwords like Spanish `edificado`), ranks passages by claim-token + alias + year recall, picks the **best 5 English passages**, and sends them to Gemini in **one batched call** (`judge_batch`).
10. **4 Deterministic Code Checks:**
    - **(a) Verbatim quote:** `quote_exists_in_excerpt()` verifies the quoted line literally exists in the chosen passage.
    - **(b) Years & numbers:** Checks dates/numbers match — and if a claim says `"completed"` / `"finished"` in a year while the excerpt gives a range (e.g. `"between 1003 and 1010"`), any year before the **end** of the range (`1003..1009`) is blocked from `Has proof`. (Word-for-word name matching is intentionally left to Gemini so aliases like `Tanjore` / `Thanjavur` / `Brihadisvara` work naturally.)
    - **(c) Belief / supernatural guard:** God, miracle, divine, and oral-tradition phrasing can **never** receive `Has proof` — at most `People's story`.
    - **(d) Source allowlist:** Only the 7 approved hosts pass Tier 1; `sacred-texts.com` is clamped strictly to `People's story` only.
11. **Tier 2 Fallback (only on `no_evidence`):** Calls `WikipediaFallbackAdapter` (official Wikimedia APIs with compliant `User-Agent`). Runs the exact same checks, clamping factual matches to **`secondary_reference`** (`From Wikipedia` / `From Wikidata`) — never green `Has proof`.
12. **Response enrichment:** Attaches an optional **`Auto-translated`** plain-language summary (keeping `citation.excerpt`, `source_url`, and `sha256` **100% untouched**), plus 3 **location-scoped follow-up questions** anchored to the checked site name.
13. **Presentation & Voice Playback:** Displays stacked full-width card on mobile (`< sm`), side-by-side medallion card on tablet, and a **2-column editorial grid** on laptops (`lg+`). Tapping **Listen** sends the verdict summary to `POST /public/tts` (Sarvam `bulbul:v4-flash`) and streams `audio/wav` inline.

---

## Core Concepts Used

- **Retrieval-Augmented Verification (RAG without hallucination):** The LLM never answers from training memory; it only judges a claim against retrieved passages passed in the request.
- **Deterministic Post-LLM Guardrails:** Code — not the model — enforces verbatim quote presence, numeric/year/completion-range consistency, god/miracle clamping, and domain allowlists.
- **Prompt-Injection Defense (Data/Instruction Isolation):** Untrusted user claims and fetched web pages are wrapped inside `<untrusted_claim>`, `<untrusted_passage>`, and `<untrusted_text>` XML tags with explicit system instructions to ignore commands inside data.
- **Passage-Level vs. Site-Level Classification:** A sentence inside an official gazetteer saying *"it is said that…"* is classified as `People's story`, while factual text is distinguished from oral accounts.
- **Fail-Closed Error Handling:** Rate limits (`429`), timeouts, malformed JSON, or missing API keys always return `Could not check right now` — never silent guesses or fake `We don't know`.
- **Two-Tier Source Trust Model:** Primary official sources (`Has proof`) vs. secondary encyclopedia fallback (`From Wikipedia` / `From Wikidata`).
- **SHA-256 Integrity & Hash Manifest:** Every cited excerpt carries a SHA-256 digest; repository migrations/fixtures are verified against `data/manifest.json` via `scripts/verify_manifest.py` and `/health/ready`.
- **Cross-Lingual Verification with Untouched Evidence:** Non-English queries translate *inward* for search and *outward* for the summary, leaving the proof excerpt untouched.
- **Adapter Pattern & Dependency Inversion:** `SearchAdapter` and `LLMAdapter` protocols make search and AI providers swappable without touching verdict logic.
- **Client-Side PCM WAV Audio Encoding:** Pure Web Audio API downsampling to `16 kHz` mono PCM WAV removes container/codec incompatibilities across mobile browsers.
- **Privacy-by-Design Geolocation:** `Near me` runs only on explicit tap, matches against 20 Indian heritage sites strictly in RAM using the Haversine formula, and **never stores, logs, or transmits GPS coordinates** to third parties.
- **Resilience & Production Hardening:** Sliding-window rate limiting, retry with exponential backoff (`429, 502, 503, 504`), bounded `TTLCache`, strict CORS wrapping, immutable static caching, non-root Docker container.
- **Accessible & Inclusive UX:** Color + icon + text labels (never color alone), 5-language spoken video onboarding, voice I/O, `44–48px+` touch targets, `safe-area-inset-bottom`, and `prefers-reduced-motion` support.

---

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness probe (no DB required) |
| `GET` | `/health/ready` | Readiness probe (DB ping + `data/manifest.json` SHA-256 verification) |
| `GET` | `/public/sources` | Lists the 7 approved Tier 1 sources |
| `POST` | `/public/check` | Public claim checker (`{ query, language }`) |
| `POST` | `/public/stt` | Voice-to-text via Sarvam AI `saaras:v4` (multipart audio, ≤ 5 MB / 30s) |
| `POST` | `/public/tts` | Text-to-speech via Sarvam AI `bulbul:v4-flash` (returns `audio/wav`) |
| `POST` | `/public/near-me` | Tap-only ephemeral Haversine match across 20 heritage sites |
| `POST` | `/guide/check-script`, `/records/*`, `/sources/*` | Optional guide/auditor endpoints (require Supabase auth) |

---

## Project Structure

```text
trinetra/
├── backend/
│   ├── Dockerfile                 # Production container (python:3.12-slim, non-root)
│   ├── .dockerignore
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                # FastAPI app, middleware, public & guide routes
│   │   ├── config.py              # Env-driven Settings loader
│   │   ├── schemas.py             # Pydantic v2 validation models
│   │   ├── errors.py              # JSON error envelope with request_id
│   │   ├── domain_router.py       # Heritage vs. out-of-scope router
│   │   ├── engine/                # Deterministic splitter, normalizer, rewrites
│   │   └── pipeline/
│   │       ├── adapters.py        # Archive.org, Tavily, Wikipedia discovery/fallback, LLM, cache
│   │       ├── verify.py          # Simplified 1-call batch check + 4 code guardrails + Tier 2
│   │       └── extras.py          # Location-scoped follow-ups + 20-site Near Me Haversine
│   └── tests/                     # 95 pytest tests (deterministic, offline-safe)
├── frontend/
│   ├── vercel.json                # SPA rewrite, security headers, immutable media cache
│   ├── public/
│   │   ├── images/                # hero-panorama.jpg, trinetra-eye.jpg, footer-horizon.jpg
│   │   └── videos/                # splashscreen.mp4 + intro-{en,ta,hi,te,kn}.mp4
│   └── src/
│       ├── App.tsx                # Splash -> Language -> Intro Video -> Visitor Home
│       ├── lib/i18n.ts            # Typed 5-language UI dictionary
│       └── components/            # VisitorQueryScreen, SplashScreen, LanguageScreen, IntroVideoScreen, LabelBadge
├── data/
│   ├── saved_sources.json         # Verbatim saved passages from approved URLs
│   ├── saved_results.json         # Verified cached demo results
│   ├── manifest.json              # SHA-256 integrity manifest
│   └── eval/                      # Human-labelled evaluation template
├── supabase/migrations/0001..0005 # Optional Postgres schema, RLS, share links, cache
├── scripts/verify_manifest.py     # Hash manifest verifier
├── eval/run_eval.py               # Release-gate evaluation runner
└── docs/DEPLOYMENT.md             # Full deployment checklist
```

---

## Environment Variables

Copy `.env.example` → `.env` (never commit `.env`).

| Variable | Required? | Where | Purpose |
|---|---|---|---|
| `APP_ENV` | Yes | Backend | `development` or `production` (blocks `is_fixture=true` in prod) |
| `LOCAL_DEMO_MODE` | Yes | Backend | `false` in production (hard-blocked when `APP_ENV=production`) |
| `CORS_ORIGINS` | Yes | Backend | Exact frontend URL, no trailing slash |
| `LIVE_LLM_ENABLED` | Yes | Backend | `true` to enable LLM verification |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_BASE_URL` / `LLM_API_KEY` | Yes | Backend | OpenAI-compatible LLM configuration |
| `TAVILY_API_KEY` | Recommended | Backend | Domain-restricted search + Wikipedia-discovered URL extraction |
| `SARVAM_API_KEY` | Optional | Backend | Enables Voice Mode (`/public/stt` & `/public/tts`) |
| `SUPABASE_*` / `DATABASE_URL` | Optional | Backend | Only needed when enabling guide sign-in & saved scripts |
| `VITE_APP_ENV` | Yes | Frontend (**Config**) | `production` |
| `VITE_API_BASE_URL` | Yes | Frontend (**Config**) | Backend origin URL (no trailing slash) |

---

## Local Setup

```powershell
# 1. Environment
copy .env.example .env

# 2. Backend (Windows PowerShell)
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\pytest -q
$env:APP_ENV="development"; $env:LOCAL_DEMO_MODE="true"
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** *(no sign-in needed)*.

---

## Deployment (Render + Vercel)

1. **Backend (Render Web Service):**
   - Runtime: `Docker` | Dockerfile Path: `backend/Dockerfile` | Build Context: `.`
   - Health Check Path: `/health`
   - Set `APP_ENV=production`, `LOCAL_DEMO_MODE=false`, `CORS_ORIGINS=https://<your-vercel-app>`, `LIVE_LLM_ENABLED=true`, `LLM_*`, `TAVILY_API_KEY`, and optionally `SARVAM_API_KEY`.
2. **Frontend (Vercel):**
   - Root Directory: `frontend` (picks up `frontend/vercel.json` automatically).
   - Add `VITE_APP_ENV=production` and `VITE_API_BASE_URL=https://<your-render-api>` as **Config** (public).
3. **Verify:** Visit `https://<your-render-api>/health` and run a claim on your Vercel URL.

---

## Testing & Evaluation Gate

```powershell
# Backend unit & integration tests (95 tests)
backend\.venv\Scripts\python.exe -m pytest -q -c backend\pyproject.toml backend\tests

# Hash manifest integrity (8 tracked files)
backend\.venv\Scripts\python.exe scripts\verify_manifest.py

# Frontend type-check & production build
npm --prefix frontend run build
```

> **Release Evaluation Gate: `NOT MET`**  
> Production rollout to real tour guides requires **0 false `Has proof` verdicts on ≥ 200 human-labelled real statements**. Currently `0` real human-labelled statements exist in `data/eval/real_sentences_template.csv` (never fabricated). Run:
> ```powershell
> backend\.venv\Scripts\python.exe eval\run_eval.py --eval-csv data\eval\real_sentences_template.csv --records-csv <real_records.csv> --require-gate
> ```
