import { useEffect, useState } from "react";
import type { Citation, SummaryLabel, VerdictLabel } from "../types";
import { LabelBadge } from "./LabelBadge";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");

interface SharedScriptData {
  title: string;
  site_id: string;
  language: string;
  test_data: boolean;
  review_notice: string;
  sentences: {
    sentence_index: number;
    sentence_text: string;
    summary_label: SummaryLabel;
    summary_display_label: string;
    claims: {
      claim_text: string;
      label: VerdictLabel;
      display_label: string;
      citation: Citation | null;
      rewrite_text: string;
      mismatches: { kind: string; claim_value: string; record_values: string[] }[];
    }[];
  }[];
}

export function SharedScriptView({
  token,
  onBack,
}: {
  token: string;
  onBack: () => void;
}) {
  const [script, setScript] = useState<SharedScriptData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void fetch(`${API_BASE}/public/scripts/${encodeURIComponent(token)}`)
      .then(async (r) => {
        if (!r.ok) {
          throw new Error(r.status === 404 ? "Shared script not found." : `Could not load (${r.status}).`);
        }
        return (await r.json()) as SharedScriptData;
      })
      .then(setScript)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load shared script."));
  }, [token]);

  return (
    <div className="space-y-4">
      <button
        type="button"
        onClick={onBack}
        className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-800 hover:bg-stone-100"
      >
        &larr; Ask a visitor question
      </button>

      {error && (
        <p role="alert" className="rounded-md border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900">
          {error}
        </p>
      )}

      {!error && !script && <p className="text-sm text-stone-600">Loading shared script...</p>}

      {script && (
        <>
          {script.test_data && (
            <div className="rounded-md border border-amber-400 bg-amber-100 px-3 py-2 text-xs font-bold text-amber-950">
              TEST DATA — Fictional fixture records. Never real history.
            </div>
          )}

          <section className="rounded-xl border border-stone-200 bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-bold text-stone-900">{script.title}</h2>
              <span className="rounded border border-stone-300 bg-stone-100 px-2.5 py-0.5 text-xs font-medium text-stone-800">
                {script.review_notice}
              </span>
            </div>
            <p className="mt-1 text-xs text-stone-600">
              Shared tour script · read-only view (no sign-in needed)
            </p>
          </section>

          {script.sentences.map((sent) => (
            <article key={sent.sentence_index} className="rounded-xl border border-stone-200 bg-white p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-3">
                <p className="text-sm font-medium text-stone-900">{sent.sentence_text}</p>
                <LabelBadge label={sent.summary_label} />
              </div>

              <div className="mt-3 space-y-3">
                {sent.claims.map((claim, idx) => (
                  <div key={idx} className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-xs">
                    <LabelBadge label={claim.label} />
                    <p className="mt-2 text-sm text-stone-900">{claim.rewrite_text || claim.claim_text}</p>
                    {claim.citation && (
                      <dl className="mt-2 grid gap-1 rounded border border-stone-200 bg-white p-2.5 sm:grid-cols-2">
                        <div>
                          <dt className="font-semibold text-stone-600">Source</dt>
                          <dd>{claim.citation.source_name}</dd>
                        </div>
                        <div>
                          <dt className="font-semibold text-stone-600">Item / ref</dt>
                          <dd><code>{claim.citation.record_ref}</code></dd>
                        </div>
                        <div className="sm:col-span-2">
                          <dt className="font-semibold text-stone-600">Excerpt</dt>
                          <dd className="italic">{claim.citation.excerpt}</dd>
                        </div>
                      </dl>
                    )}
                  </div>
                ))}
              </div>
            </article>
          ))}
        </>
      )}
    </div>
  );
}
