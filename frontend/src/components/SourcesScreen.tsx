import { useEffect, useState } from "react";
import { apiFetch, ApiError } from "../lib/api";
import type { CitationDomainId, SourceRegistryItem, UserRole } from "../types";

const DOMAIN_META: Record<CitationDomainId, { title: string; scope: string; rule: string }> = {
  inscriptions_archaeology: {
    title: "inscriptions_archaeology",
    scope: "Epigraphy, dates, monument records",
    rule: "Can support Documented once both source and individual record are approved.",
  },
  archives_history: {
    title: "archives_history",
    scope: "Gazetteers, records, historical context",
    rule: "For Internet Archive, cite the specific item and original publication, not the website.",
  },
  mythology_oral_tradition: {
    title: "mythology_oral_tradition",
    scope: "Folklore, translations, audio-visual",
    rule: "Can support Local tradition ONLY — never Documented.",
  },
};

const DOMAIN_ORDER: CitationDomainId[] = [
  "inscriptions_archaeology",
  "archives_history",
  "mythology_oral_tradition",
];

function StatusBadge({ status }: { status: "candidate" | "approved" }) {
  const isApproved = status === "approved";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold ${
        isApproved
          ? "border-emerald-300 bg-emerald-50 text-emerald-900"
          : "border-amber-300 bg-amber-50 text-amber-950"
      }`}
    >
      <svg
        className="h-3.5 w-3.5"
        fill="none"
        viewBox="0 0 24 24"
        stroke="currentColor"
        strokeWidth={2}
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d={
            isApproved
              ? "M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
              : "M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
          }
        />
      </svg>
      <span>{isApproved ? "Approved" : "Candidate"}</span>
    </span>
  );
}

export function SourcesScreen({
  token,
  role,
}: {
  token: string;
  role: UserRole;
}) {
  const [sources, setSources] = useState<SourceRegistryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function loadSources() {
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<{ sources: SourceRegistryItem[] }>("/sources", token);
      setSources(data.sources);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load sources.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadSources();
  }, [token]);

  async function handleReview(source: SourceRegistryItem, status: "candidate" | "approved") {
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/sources/${source.id}/review`, token, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      setMessage(`"${source.source_name}" marked as ${status}.`);
      void loadSources();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Source update failed.");
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-stone-200 bg-white p-4 sm:p-6">
        <h2 className="text-lg font-semibold text-stone-900">Citation sources registry</h2>
        <p className="mt-1 text-sm text-stone-600">
          All listed sources start as <strong>Candidate</strong>. Only auditors approve sources, and only approved sources can support a label.
          No runtime scraping is used — records enter via CSV import and are reviewed individually.
        </p>

        {error && (
          <p role="alert" className="mt-3 rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-900">
            {error}
          </p>
        )}
        {message && (
          <p aria-live="polite" className="mt-3 rounded border border-stone-300 bg-stone-50 px-3 py-2 text-sm text-stone-800">
            {message}
          </p>
        )}
      </section>

      {loading ? (
        <p className="text-sm text-stone-600">Loading sources...</p>
      ) : (
        DOMAIN_ORDER.map((domainId) => {
          const meta = DOMAIN_META[domainId];
          const items = sources.filter((s) => s.domain === domainId);
          return (
            <section
              key={domainId}
              className="rounded-xl border border-stone-200 bg-white p-4 sm:p-6"
            >
              <div className="border-b border-stone-200 pb-3">
                <h3 className="font-mono text-base font-bold text-stone-900">{meta.title}</h3>
                <p className="text-sm text-stone-700">{meta.scope}</p>
                <p className="mt-1 text-xs font-medium text-stone-600">{meta.rule}</p>
              </div>

              <div className="mt-4 space-y-3">
                {items.map((src) => (
                  <article
                    key={src.id}
                    className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-sm sm:p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-stone-900">{src.source_name}</span>
                        <StatusBadge status={src.status} />
                        {src.is_fixture && (
                          <span className="rounded border border-amber-500 bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-950">
                            TEST DATA
                          </span>
                        )}
                      </div>
                      <span className="rounded border border-stone-300 bg-white px-2 py-0.5 text-xs font-medium text-stone-800">
                        {src.record_count} record{src.record_count === 1 ? "" : "s"}
                      </span>
                    </div>

                    <dl className="mt-2 grid gap-1.5 text-xs text-stone-700 sm:grid-cols-2">
                      <div>
                        <dt className="font-semibold text-stone-600">Base URL</dt>
                        <dd className="break-all">
                          {src.base_url ? (
                            <a
                              href={src.base_url}
                              target="_blank"
                              rel="noreferrer"
                              className="underline hover:text-stone-950"
                            >
                              {src.base_url}
                            </a>
                          ) : (
                            <span className="italic text-stone-500">To be chosen by a human</span>
                          )}
                        </dd>
                      </div>
                      <div>
                        <dt className="font-semibold text-stone-600">Licence</dt>
                        <dd>{src.licence}</dd>
                      </div>
                      <div className="sm:col-span-2">
                        <dt className="font-semibold text-stone-600">Access notes</dt>
                        <dd>{src.access_notes || "—"}</dd>
                      </div>
                    </dl>

                    {role === "auditor" && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {src.status === "candidate" ? (
                          <button
                            type="button"
                            onClick={() => void handleReview(src, "approved")}
                            className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                          >
                            Approve source
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => void handleReview(src, "candidate")}
                            className="rounded border border-amber-500 bg-white px-3 py-1 text-xs font-semibold text-amber-950 hover:bg-amber-50"
                          >
                            Set back to candidate
                          </button>
                        )}
                      </div>
                    )}
                  </article>
                ))}
              </div>
            </section>
          );
        })
      )}
    </div>
  );
}
