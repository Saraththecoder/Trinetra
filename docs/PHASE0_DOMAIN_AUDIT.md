# Trinetra Phase 0 — Approved Domain Search, Fetch & Terms Audit

Measured read-only on `2026-12-30` with `User-Agent: TrinetraBot/0.1` (no CAPTCHA/WAF bypass, no undocumented private API probing).

## Summary Matrix

| Domain | Category | DNS | `robots.txt` | Direct Fetch | Bot/WAF Gate | Official Public API | Terms Notes | Phase 1–5 Strategy |
|---|---|---|---|---|---|---|---|---|
| `archive.org` | Archives & history | OK | `200` (only `/control/`, `/report/` disallowed) | **`200` JSON** (`advancedsearch.php`, 116 ms) | None | **Yes** (`advancedsearch.php`, `/metadata/<id>`) | Cite specific item + original publication; check licence per item | **Direct API search + fetch** (Tier 1) |
| `bharatshri.asi.gov.in` | Inscriptions & archaeology | OK | `404` | **`200` HTML** (61 KB) | None observed | None | Free for education, research & scholarly citation with attribution (`Source: BharatSHRI.org – Archaeological Survey of India`); no commercial mass redistribution | **Search adapter (`site:`) + optional direct fetch** |
| `ignca.gov.in` | Oral tradition | OK | `403` | **`200` HTML** (349 KB) | `robots.txt` returns `403` | None | Terms prohibit reproducing text/assets without written permission; attribution required | **Search adapter (`site:`) short quoted excerpt + attribution only** (no bulk fetch) |
| `indianculture.gov.in` | Archives & history | OK | `200` (`Disallow:` empty — open) | **`200` HTML** (1.4 KB React SPA shell) | None observed | None documented | Standard GoI copyright & acceptable-use policy | **Search adapter (`site:`)** (direct fetch returns empty JS shell only) |
| `whc.unesco.org` | Inscriptions & archaeology | OK | `200` (`Content-Signal: search=yes,ai-input=yes,ai-train=no,use=reference`) | **`403`** (`Just a moment...`) | **Cloudflare challenge** | `data.unesco.org` Open Data API v2.1 (separate catalog) | Real-time reference/ai-input explicitly allowed; AI training & derivatives/resale prohibited | **Search adapter (`site:`)**; never bypass Cloudflare; explore `data.unesco.org` only if needed |
| `sacred-texts.com` | Oral tradition | OK | `200` (`Allow: /`; `/signup`, `/login` disallowed) | **`403`** | **Edge bot block** | None | Verify edition licence; folklore never supports `Documented` | **Search adapter (`site:`)**; never bypass bot block |
| `abhilekh-patal.in` | Archives & history | OK | `202` empty | **`202` empty** | **AWS WAF (`x-amzn-waf-action: challenge`)** | None | Standard GoI terms; manual/official access recommended | **Search adapter (`site:`)**; never bypass WAF |

## Key Engineering Decision for Phases 1–5
1. **Direct live API/fetch works cleanly out of the box for `archive.org`** (official JSON `advancedsearch.php` + item metadata).
2. **All 6 other domains cannot be reliably scraped directly** (3 block bots with Cloudflare/AWS WAF, 1 is an empty React SPA shell, 1 returns `403` on `robots.txt` with strict reproduction terms, and 1 has no public API).
3. Therefore, our **swappable `SearchAdapter`** should combine:
   - **`ArchiveOrgAdapter`** — direct free official JSON API (works right now with **zero API keys**!).
   - **`WebSearchAdapter`** — restricted to `site:<approved_domain>` for the remaining 6 domains (pluggable via env vars: **Gemini Search Grounding** if billing/grounding quota is enabled, **Brave Search API**, **Tavily**, or **Serper** — with `Unverified (reason: search_failure | quota_error | no_evidence)` fail-closed fallback!).
4. **Never bypass Cloudflare, AWS WAF, or CAPTCHAs.**
5. **Passage-level classification:** Classify the **passage text**, not just the website (e.g. a gazetteer saying *"it is said that..."* → `Local tradition`; `sacred-texts.com` / `ignca.gov.in` folklore can **never** produce `Documented`).
