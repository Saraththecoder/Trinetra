import { useEffect, useState, type FormEvent } from "react";
import type { SummaryLabel, VerdictLabel } from "../types";
import { LabelBadge } from "./LabelBadge";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");

const REASON_TEXT: Record<string, string> = {
  no_evidence: "No adequate evidence was found in the 7 approved heritage sources.",
  search_failure: "Approved source search failed or timed out. Never answered from memory.",
  quota_error: "Upstream API quota or rate limit was reached (HTTP 429). Try again shortly.",
  quote_not_found: "Model quote did not exist verbatim in the fetched source text.",
  mismatch: "A date, number, or name did not match the fetched excerpt.",
  not_same_subject: "Found text was about a different temple, person, or event.",
  not_direct_support: "Found text did not directly support or contradict the exact claim.",
  incomplete_support: "Found text did not support every main part of the claim (who, what, when).",
  unverified_ignca_source: "IGNCA page was not clearly an ASI or scholarly publication.",
  out_of_scope: "Trinetra covers heritage sites, history, and local tradition only.",
  llm_failure: "Verification model returned an invalid response. Failed closed.",
};

interface PublicClaim {
  sentence_index: number;
  claim_index: number;
  claim_text: string;
  label: VerdictLabel;
  display_label: string;
  reason: string;
  detected_domain: string;
  out_of_scope: boolean;
  citation: {
    domain: string;
    source_name: string;
    source_url: string;
    item_ref: string;
    excerpt: string;
    checked_at: string;
    sha256: string;
    is_saved_source?: boolean;
    saved_at?: string | null;
  } | null;
  mismatches: { kind: string; claim_value: string; record_values: string[] }[];
  rewrite_text: string;
  review_notice: string;
  from_cache?: boolean;
}

interface PublicCheckResponse {
  review_notice: string;
  follow_up_questions?: string[];
  sentences: {
    sentence_index: number;
    sentence_text: string;
    summary_label: SummaryLabel;
    summary_display_label: string;
    claims: PublicClaim[];
  }[];
}

interface NearMeResponse {
  matched: boolean;
  message: string;
  suggested_site: {
    site_id: string;
    name: string;
    distance_km: number;
    suggested_questions: string[];
  } | null;
}

interface ApprovedSource {
  source_name: string;
  host: string;
  domain: string;
  is_folklore: boolean;
}

export function VisitorQueryScreen() {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<PublicCheckResponse | null>(null);
  const [sources, setSources] = useState<ApprovedSource[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [nearBusy, setNearBusy] = useState(false);
  const [nearStatus, setNearStatus] = useState<string | null>(null);
  const [nearCandidate, setNearCandidate] = useState<NearMeResponse["suggested_site"]>(null);
  const [confirmedSite, setConfirmedSite] = useState<NearMeResponse["suggested_site"]>(null);

  useEffect(() => {
    void fetch(`${API_BASE}/public/sources`)
      .then((r) => (r.ok ? r.json() : { sources: [] }))
      .then((d) => setSources(d.sources ?? []))
      .catch(() => {});
  }, []);

  function handleNearMeTap() {
    setNearStatus(null);
    setNearCandidate(null);
    setConfirmedSite(null);
    if (!navigator.geolocation) {
      setNearStatus("Location is not supported in this browser.");
      return;
    }
    setNearBusy(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const resp = await fetch(`${API_BASE}/public/near-me`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              lat: pos.coords.latitude,
              lon: pos.coords.longitude,
            }),
          });
          if (!resp.ok) {
            setNearStatus("Could not check nearby heritage sites.");
            return;
          }
          const data = (await resp.json()) as NearMeResponse;
          if (!data.matched || !data.suggested_site) {
            setNearStatus(data.message);
            return;
          }
          setNearCandidate(data.suggested_site);
        } catch {
          setNearStatus("Could not reach backend API.");
        } finally {
          setNearBusy(false);
        }
      },
      () => {
        setNearStatus("Location permission was declined or unavailable.");
        setNearBusy(false);
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 0 },
    );
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const resp = await fetch(`${API_BASE}/public/check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => null);
        setError(body?.error?.message ?? `Check failed (${resp.status}).`);
        return;
      }
      setResult((await resp.json()) as PublicCheckResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reach backend API.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-stone-200 bg-white p-5 shadow-sm sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-bold tracking-tight text-stone-900">
            Ask a heritage question or check a claim
          </h2>
          <span className="rounded-md border border-stone-300 bg-stone-100 px-2.5 py-1 text-xs font-medium text-stone-800">
            Auto-checked, not human reviewed
          </span>
        </div>
        <p className="mt-1.5 text-sm text-stone-600">
          No sign-in needed. Heritage sites, history, and local tradition only — every claim is labeled{" "}
          <strong>Has proof</strong>, <strong>People&apos;s story</strong>,{" "}
          <strong>Records say different</strong>, or <strong>We don&apos;t know</strong> (which does not mean false).
        </p>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          <label htmlFor="public-query" className="sr-only">
            Heritage question or claim
          </label>
          <textarea
            id="public-query"
            rows={3}
            required
            maxLength={1000}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Paste a story, date, or monument claim to check..."
            className="w-full rounded-lg border border-stone-300 p-3 text-sm focus:border-stone-800 focus:outline-none focus:ring-2 focus:ring-stone-300"
          />
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-stone-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-stone-800 focus:outline-none focus:ring-2 focus:ring-stone-500 disabled:opacity-60"
          >
            {busy ? "Checking approved sources..." : "Check claim"}
          </button>
        </form>

        {error && (
          <p role="alert" className="mt-4 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-900">
            {error}
          </p>
        )}
      </section>

      {result && (
        <section className="space-y-4" aria-label="Verification results">
          <p className="text-xs font-medium text-stone-600">
            {result.review_notice}
          </p>

          {result.sentences.map((sent) => (
            <article key={sent.sentence_index} className="rounded-xl border border-stone-200 bg-white p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-3">
                <p className="text-sm font-medium text-stone-900">{sent.sentence_text}</p>
                {sent.summary_display_label === "Could not check right now" ? (
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-stone-400 bg-stone-200 px-2.5 py-0.5 text-xs font-semibold text-stone-900">
                    Could not check right now
                  </span>
                ) : (
                  <LabelBadge label={sent.summary_label} />
                )}
              </div>

              <div className="mt-3 space-y-3">
                {sent.claims.map((claim) => (
                  <div key={claim.claim_index} className="rounded-lg border border-stone-200 bg-stone-50 p-3.5 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      {["search_failure", "quota_error", "llm_failure"].includes(claim.reason) ? (
                        <span className="inline-flex items-center gap-1.5 rounded-md border border-stone-400 bg-stone-200 px-2.5 py-0.5 text-xs font-semibold text-stone-900">
                          <svg className="h-3.5 w-3.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                            <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m0 3.75h.008M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                          </svg>
                          <span>Could not check right now</span>
                        </span>
                      ) : (
                        <LabelBadge label={claim.label} />
                      )}
                      <span className="rounded border border-stone-300 bg-white px-2 py-0.5 font-mono text-stone-700">
                        {claim.detected_domain}
                      </span>
                      {claim.from_cache && (
                        <span className="rounded border border-stone-300 bg-white px-2 py-0.5 text-stone-600">
                          cached
                        </span>
                      )}
                      <span className="text-stone-500">{claim.review_notice}</span>
                    </div>

                    <p className="mt-2 text-sm text-stone-900">{claim.claim_text}</p>

                    {claim.label === "unverified" && (
                      <p className="mt-1.5 text-stone-700">
                        <strong>Reason:</strong> {REASON_TEXT[claim.reason] ?? claim.reason}
                        {claim.reason === "no_evidence" && " (Does not mean this claim is false.)"}
                      </p>
                    )}

                    {claim.mismatches.length > 0 && (
                      <p className="mt-2 rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-rose-900">
                        Mismatch:{" "}
                        {claim.mismatches
                          .map((m) => `${m.kind} (${m.claim_value} vs ${m.record_values.join(", ") || "none"})`)
                          .join("; ")}
                      </p>
                    )}

                    {claim.citation && (
                      <dl className="mt-3 grid gap-1.5 rounded border border-stone-200 bg-white p-3 sm:grid-cols-2">
                        {claim.citation.is_saved_source && (
                          <div className="sm:col-span-2 rounded border border-amber-300 bg-amber-50 px-2.5 py-1 text-amber-950 font-semibold">
                            Saved source (saved {claim.citation.saved_at ?? "unknown date"}) — verify directly at the link below.
                          </div>
                        )}
                        <div>
                          <dt className="font-semibold text-stone-600">Source</dt>
                          <dd>{claim.citation.source_name}</dd>
                        </div>
                        <div>
                          <dt className="font-semibold text-stone-600">Item / page ref</dt>
                          <dd><code>{claim.citation.item_ref}</code></dd>
                        </div>
                        <div className="sm:col-span-2">
                          <dt className="font-semibold text-stone-600">URL</dt>
                          <dd className="break-all">
                            <a
                              href={claim.citation.source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="underline hover:text-stone-950"
                            >
                              {claim.citation.source_url}
                            </a>
                          </dd>
                        </div>
                        <div className="sm:col-span-2">
                          <dt className="font-semibold text-stone-600">Excerpt</dt>
                          <dd className="italic">{claim.citation.excerpt}</dd>
                        </div>
                        <div className="sm:col-span-2">
                          <dt className="font-semibold text-stone-600">Date checked / SHA-256</dt>
                          <dd className="break-all font-mono">
                            {claim.citation.checked_at} | {claim.citation.sha256}
                          </dd>
                        </div>
                      </dl>
                    )}
                  </div>
                ))}
              </div>
            </article>
          ))}
        </section>
      )}

      {/* Optional follow-up questions & tap-only Near me come last */}
      {result?.follow_up_questions && result.follow_up_questions.length > 0 && (
        <section className="rounded-xl border border-stone-200 bg-white p-4 text-xs text-stone-700">
          <h3 className="font-semibold text-stone-900">Follow-up questions</h3>
          <div className="mt-2 flex flex-col gap-1.5">
            {result.follow_up_questions.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => setQuery(q)}
                className="rounded-md border border-stone-200 bg-stone-50 px-3 py-2 text-left text-xs text-stone-800 hover:bg-stone-100 focus:outline-none focus:ring-2 focus:ring-stone-300"
              >
                {q}
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-xl border border-stone-200 bg-white p-4 text-xs text-stone-700">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-stone-900">Near me (optional)</h3>
            <p className="text-stone-600">
              Checked only when you tap. Coordinates are never stored.
            </p>
          </div>
          <button
            type="button"
            disabled={nearBusy}
            onClick={handleNearMeTap}
            className="rounded-md border border-stone-400 bg-white px-3 py-1.5 text-xs font-semibold text-stone-900 hover:bg-stone-100 disabled:opacity-60"
          >
            {nearBusy ? "Checking..." : "Near me"}
          </button>
        </div>

        {nearStatus && <p className="mt-2 text-stone-700">{nearStatus}</p>}

        {nearCandidate && (
          <div className="mt-3 rounded-md border border-stone-300 bg-stone-50 p-3">
            <p className="text-stone-900">
              Nearest pilot site: <strong>{nearCandidate.name}</strong> (~{nearCandidate.distance_km} km away). Use this site?
            </p>
            <div className="mt-2 flex gap-2">
              <button
                type="button"
                onClick={() => {
                  setConfirmedSite(nearCandidate);
                  setNearCandidate(null);
                }}
                className="rounded bg-stone-900 px-3 py-1 text-xs font-semibold text-white hover:bg-stone-800"
              >
                Confirm {nearCandidate.name}
              </button>
              <button
                type="button"
                onClick={() => setNearCandidate(null)}
                className="rounded border border-stone-300 bg-white px-3 py-1 text-xs font-semibold text-stone-800 hover:bg-stone-100"
              >
                Not now
              </button>
            </div>
          </div>
        )}

        {confirmedSite && (
          <div className="mt-3 rounded-md border border-emerald-200 bg-emerald-50 p-3">
            <p className="font-semibold text-emerald-950">
              Suggested questions for {confirmedSite.name}:
            </p>
            <div className="mt-2 flex flex-col gap-1.5">
              {confirmedSite.suggested_questions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => setQuery(q)}
                  className="rounded border border-emerald-300 bg-white px-3 py-1.5 text-left text-xs text-stone-900 hover:bg-emerald-100"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {sources.length > 0 && (
        <section className="rounded-xl border border-stone-200 bg-white p-4 text-xs text-stone-700">
          <h3 className="font-semibold text-stone-900">Approved sources (searched exclusively)</h3>
          <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
            {sources.map((s) => (
              <li key={s.host} className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-stone-900">{s.source_name}</span>
                <code className="text-stone-500">({s.host})</code>
                {s.is_folklore && (
                  <span className="rounded border border-indigo-200 bg-indigo-50 px-1.5 py-0.5 text-indigo-900">
                    People&apos;s story only
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
