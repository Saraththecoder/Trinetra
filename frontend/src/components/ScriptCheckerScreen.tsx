import { useEffect, useState, type FormEvent } from "react";
import { apiFetch, ApiError } from "../lib/api";
import type { ClaimItem, ScriptDetail, ScriptSummary, UserRole } from "../types";
import { LabelBadge } from "./LabelBadge";

interface Props {
  token: string;
  role: UserRole;
  defaultSiteId: string;
  onScriptChange: (script: ScriptDetail | null) => void;
}

export function ScriptCheckerScreen({ token, role, defaultSiteId, onScriptChange }: Props) {
  const [siteId, setSiteId] = useState(defaultSiteId);
  const [language, setLanguage] = useState("en");
  const [title, setTitle] = useState("Pilot walk script");
  const [rawScript, setRawScript] = useState("");
  const [savedScripts, setSavedScripts] = useState<ScriptSummary[]>([]);
  const [active, setActive] = useState<ScriptDetail | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [openCitationId, setOpenCitationId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadSaved() {
    try {
      const data = await apiFetch<{ scripts: ScriptSummary[] }>("/guide/scripts", token);
      setSavedScripts(data.scripts);
    } catch {
      // Non-fatal on initial mount
    }
  }

  useEffect(() => {
    void loadSaved();
  }, [token]);

  function hydrateEdits(script: ScriptDetail) {
    const next: Record<string, string> = {};
    for (const s of script.sentences) {
      for (const c of s.claims) {
        next[c.id] = c.rewrite_text ?? c.claim_text;
      }
    }
    setEdits(next);
  }

  async function handleCheck(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    setBusy(true);
    try {
      const result = await apiFetch<ScriptDetail>("/guide/check-script", token, {
        method: "POST",
        body: JSON.stringify({
          site_id: siteId.trim().toLowerCase() || "tiruvannamalai",
          language: language.trim() || "en",
          title: title.trim() || "Untitled script",
          script: rawScript,
        }),
      });
      setActive(result);
      onScriptChange(result);
      hydrateEdits(result);
      setMessage("Script checked. Review each claim before approving.");
      void loadSaved();
    } catch (err) {
      if (err instanceof ApiError) {
        const detailText = err.details
          .map((d) => {
            const field = d.field ?? (d.loc ? d.loc.slice(1).join(".") : "");
            const msg = d.message ?? d.msg ?? "";
            return field ? `${field}: ${msg}` : msg;
          })
          .filter(Boolean)
          .join("; ");
        setError(
          `${err.message}${detailText ? ` — ${detailText}` : ""} (request: ${err.requestId})`,
        );
      } else {
        setError("Check failed.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenSaved(id: string) {
    setError(null);
    setMessage(null);
    setBusy(true);
    try {
      const detail = await apiFetch<ScriptDetail>(`/guide/scripts/${id}`, token);
      setActive(detail);
      onScriptChange(detail);
      hydrateEdits(detail);
      setRawScript(detail.raw_script);
      setTitle(detail.title);
      setSiteId(detail.site_id);
      setLanguage(detail.language);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load script.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveClaim(
    claim: ClaimItem,
    verdictAction?: "approve" | "reject",
  ) {
    if (!active) return;
    setError(null);
    setMessage(null);
    try {
      await apiFetch<ClaimItem>(`/guide/scripts/${active.id}/claims/${claim.id}`, token, {
        method: "PATCH",
        body: JSON.stringify({
          rewrite_text: edits[claim.id] ?? claim.rewrite_text,
          ...(verdictAction ? { verdict_action: verdictAction } : {}),
        }),
      });
      const refreshed = await apiFetch<ScriptDetail>(`/guide/scripts/${active.id}`, token);
      setActive(refreshed);
      onScriptChange(refreshed);
      hydrateEdits(refreshed);
      setMessage(verdictAction ? `Suggestion ${verdictAction}d.` : "Rewrite saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Update failed.");
    }
  }

  async function handleShareScript() {
    if (!active) return;
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<{ share_path: string }>(`/guide/scripts/${active.id}/share`, token, {
        method: "POST",
      });
      const url = `${window.location.origin}${res.share_path}`;
      setShareUrl(url);
      setMessage("Shareable visitor link created (no sign-in required to open).");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create share link.");
    }
  }

  async function handleApproveScript() {
    if (!active) return;
    setError(null);
    setMessage(null);
    setBusy(true);
    try {
      const approved = await apiFetch<ScriptDetail>(`/guide/scripts/${active.id}/approve`, token, {
        method: "POST",
      });
      setActive(approved);
      onScriptChange(approved);
      setMessage("Script approved and ready to export.");
      void loadSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Approval failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-stone-200 bg-white p-4 sm:p-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-stone-900">Check a guide script</h2>
            <p className="text-sm text-stone-600">
              Every sentence is split into atomic claims and checked against reviewed records for the selected site only.
            </p>
          </div>
          {savedScripts.length > 0 && (
            <div className="min-w-48">
              <label htmlFor="saved-scripts" className="block text-xs font-medium text-stone-700">
                Open saved script
              </label>
              <select
                id="saved-scripts"
                value={active?.id ?? ""}
                onChange={(e) => e.target.value && void handleOpenSaved(e.target.value)}
                className="mt-1 w-full rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
              >
                <option value="">Select a script...</option>
                {savedScripts.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} ({s.status})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <form onSubmit={handleCheck} className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="script-title" className="block text-xs font-medium text-stone-700">
                Title
              </label>
              <input
                id="script-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={200}
                className="mt-1 w-full rounded-md border border-stone-300 px-3 py-1.5 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
              />
            </div>
            <div>
              <label htmlFor="site-id" className="block text-xs font-medium text-stone-700">
                Site ID
              </label>
              <input
                id="site-id"
                value={siteId}
                onChange={(e) => setSiteId(e.target.value)}
                required
                className="mt-1 w-full rounded-md border border-stone-300 px-3 py-1.5 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
              />
            </div>
            <div>
              <label htmlFor="language" className="block text-xs font-medium text-stone-700">
                Language
              </label>
              <input
                id="language"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                required
                className="mt-1 w-full rounded-md border border-stone-300 px-3 py-1.5 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
              />
            </div>
          </div>

          <div>
            <label htmlFor="raw-script" className="block text-xs font-medium text-stone-700">
              Guide script
            </label>
            <textarea
              id="raw-script"
              rows={6}
              required
              value={rawScript}
              onChange={(e) => setRawScript(e.target.value)}
              placeholder="Paste the tour guide script here..."
              className="mt-1 w-full rounded-md border border-stone-300 p-3 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={busy}
              className="rounded-md bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-800 focus:outline-none focus:ring-2 focus:ring-stone-500 disabled:opacity-60"
            >
              {busy ? "Checking..." : "Check script"}
            </button>
            {active && active.status !== "approved" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleApproveScript()}
                className="rounded-md border border-emerald-700 bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 focus:outline-none focus:ring-2 focus:ring-emerald-400 disabled:opacity-60"
              >
                Accept rewrites
              </button>
            )}
            {active && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleShareScript()}
                className="rounded-md border border-stone-700 bg-white px-4 py-2 text-sm font-semibold text-stone-900 hover:bg-stone-100 disabled:opacity-60"
              >
                Share link
              </button>
            )}
            {active?.status === "approved" && (
              <span className="rounded-md border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-900">
                Approved
              </span>
            )}
          </div>
        </form>

        {error && (
          <p role="alert" className="mt-4 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-900">
            {error}
          </p>
        )}
        {message && (
          <p aria-live="polite" className="mt-4 rounded-md border border-stone-300 bg-stone-50 px-3 py-2 text-sm text-stone-800">
            {message}
          </p>
        )}
        {shareUrl && (
          <div className="mt-3 rounded-md border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-950">
            <strong>Visitor link (no sign-in):</strong>{" "}
            <a href={shareUrl} className="break-all underline">
              {shareUrl}
            </a>
          </div>
        )}
      </section>

      {active && (
        <section className="space-y-4" aria-label="Per-claim verdicts">
          {(() => {
            const allClaims = active.sentences.flatMap((s) => s.claims);
            const included = allClaims.filter((c) => c.label !== "unverified");
            const unverified = allClaims.filter((c) => c.label === "unverified");
            if (allClaims.length === 0) return null;
            return (
              <div className="rounded-xl border border-stone-300 bg-white p-4 sm:p-5">
                <h3 className="text-sm font-semibold text-stone-900">
                  Suggested combined rewrite (from fixed templates &amp; reviewed records)
                </h3>
                {included.length > 0 ? (
                  <p className="mt-2 rounded-md border border-stone-200 bg-stone-50 p-3 text-sm text-stone-900">
                    {included.map((c) => edits[c.id] ?? c.rewrite_text ?? c.claim_text).join(" ")}
                  </p>
                ) : (
                  <p className="mt-2 text-xs text-stone-600">
                    No verified or recorded claims matched yet — all claims are held below for review.
                  </p>
                )}
                {unverified.length > 0 && (
                  <div className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                    <p className="font-semibold">
                      Removed / flagged for guide to check ({unverified.length}):
                    </p>
                    <ul className="mt-1 list-disc pl-4 space-y-0.5">
                      {unverified.map((c) => (
                        <li key={c.id}>{c.claim_text}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            );
          })()}

          <h3 className="text-base font-semibold text-stone-900">
            Results — {active.title} ({active.sentences.length} sentence{active.sentences.length === 1 ? "" : "s"})
          </h3>

          {active.sentences.map((sent) => (
            <article key={sent.sentence_index} className="rounded-xl border border-stone-200 bg-white p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-3">
                <p className="text-sm font-medium text-stone-900">
                  Sentence {sent.sentence_index + 1}: {sent.sentence_text}
                </p>
                <LabelBadge label={sent.summary_label} />
              </div>

              <div className="mt-3 space-y-4">
                {sent.claims.map((claim) => {
                  const isCitOpen = openCitationId === claim.id;
                  return (
                    <div key={claim.id} className="rounded-lg border border-stone-200 bg-stone-50 p-3 sm:p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <LabelBadge label={claim.label} />
                          {claim.detected_domain && !claim.out_of_scope && (
                            <span className="rounded border border-stone-300 bg-white px-2 py-0.5 font-mono text-xs text-stone-700">
                              {claim.detected_domain}
                            </span>
                          )}
                          {claim.out_of_scope && (
                            <span className="rounded border border-stone-400 bg-stone-200 px-2 py-0.5 text-xs font-semibold text-stone-900">
                              Out of scope (visitor rules/fees)
                            </span>
                          )}
                          <span className="text-xs text-stone-600">
                            method: <code>{claim.match_method}</code>
                          </span>
                          {claim.verdict_status === "suggested" && (
                            <span className="rounded border border-amber-400 bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-950">
                              {claim.match_method === "grounded_search"
                                ? "Live grounded suggestion — awaiting auditor approval"
                                : "LLM suggestion — awaiting auditor approval"}
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          aria-expanded={isCitOpen}
                          onClick={() => setOpenCitationId(isCitOpen ? null : claim.id)}
                          className="rounded border border-stone-300 bg-white px-2.5 py-1 text-xs font-medium text-stone-800 hover:bg-stone-100 focus:outline-none focus:ring-2 focus:ring-stone-400"
                        >
                          {isCitOpen ? "Hide details" : claim.citation ? "Open citation" : "View near matches"}
                        </button>
                      </div>

                      <p className="mt-2 text-sm text-stone-900">{claim.claim_text}</p>

                      {claim.out_of_scope && claim.domain_reason && (
                        <p className="mt-1.5 text-xs text-stone-700">
                          {claim.domain_reason}
                        </p>
                      )}

                      {claim.label === "unverified" &&
                        !claim.out_of_scope &&
                        claim.site_search_query && (
                          <p className="mt-1.5 break-all text-xs text-stone-600">
                            Routed query (<code>{claim.detected_domain}</code>):{" "}
                            <code className="rounded bg-white px-1 py-0.5 border border-stone-200">
                              {claim.site_search_query}
                            </code>
                          </p>
                        )}

                      {claim.mismatches.length > 0 && (
                        <div className="mt-2 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900">
                          <p className="font-semibold">Code-detected mismatch (cannot be Documented):</p>
                          <ul className="mt-1 list-disc pl-4">
                            {claim.mismatches.map((m, i) => (
                              <li key={i}>
                                {m.kind}: script says <strong>{m.claim_value}</strong>; record has{" "}
                                <strong>{m.record_values.join(", ") || "none"}</strong>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {isCitOpen && (
                        <div className="mt-3 rounded-md border border-stone-300 bg-white p-3 text-xs text-stone-800">
                          {claim.citation ? (
                            <dl className="grid gap-1.5 sm:grid-cols-2">
                              <div>
                                <dt className="font-semibold text-stone-600">Domain</dt>
                                <dd><code>{claim.citation.domain}</code></dd>
                              </div>
                              <div>
                                <dt className="font-semibold text-stone-600">Source</dt>
                                <dd>{claim.citation.source_name}</dd>
                              </div>
                              <div>
                                <dt className="font-semibold text-stone-600">Record ref</dt>
                                <dd><code>{claim.citation.record_ref}</code></dd>
                              </div>
                              <div>
                                <dt className="font-semibold text-stone-600">Source URL / Archive ref</dt>
                                <dd className="break-all">
                                  {claim.citation.source_url ?? "—"}
                                  {claim.citation.archive_ref ? ` | ${claim.citation.archive_ref}` : ""}
                                </dd>
                              </div>
                              <div>
                                <dt className="font-semibold text-stone-600">Last reviewed</dt>
                                <dd>{claim.citation.last_reviewed}</dd>
                              </div>
                              <div className="sm:col-span-2">
                                <dt className="font-semibold text-stone-600">SHA-256</dt>
                                <dd className="break-all font-mono">{claim.citation.sha256}</dd>
                              </div>
                              <div className="sm:col-span-2">
                                <dt className="font-semibold text-stone-600">Excerpt</dt>
                                <dd className="mt-0.5 rounded bg-stone-50 p-2 italic">{claim.citation.excerpt}</dd>
                              </div>
                              {claim.quoted_evidence && (
                                <div className="sm:col-span-2">
                                  <dt className="font-semibold text-stone-600">Verified quoted evidence</dt>
                                  <dd className="mt-0.5 rounded bg-emerald-50 p-2">{claim.quoted_evidence}</dd>
                                </div>
                              )}
                            </dl>
                          ) : (
                            <p className="text-stone-600">No verified citation attached.</p>
                          )}

                          {claim.near_matches.length > 0 && (
                            <div className="mt-3 border-t border-stone-200 pt-2">
                              <p className="font-semibold text-stone-700">Near matches for human review</p>
                              <ul className="mt-1 space-y-1.5">
                                {claim.near_matches.map((nm) => (
                                  <li key={nm.record_id} className="rounded bg-stone-50 p-2">
                                    <span className="font-mono font-semibold">{nm.record_ref}</span>{" "}
                                    ({nm.label}, score {nm.score}): {nm.claim_text}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      )}

                      <div className="mt-3">
                        <label
                          htmlFor={`rewrite-${claim.id}`}
                          className="block text-xs font-medium text-stone-700"
                        >
                          Suggested rewrite
                        </label>
                        <textarea
                          id={`rewrite-${claim.id}`}
                          rows={2}
                          value={edits[claim.id] ?? ""}
                          onChange={(e) => setEdits((prev) => ({ ...prev, [claim.id]: e.target.value }))}
                          className="mt-1 w-full rounded-md border border-stone-300 bg-white p-2 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
                        />
                        <div className="mt-2 flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => void handleSaveClaim(claim)}
                            className="rounded border border-stone-700 bg-white px-3 py-1 text-xs font-semibold text-stone-900 hover:bg-stone-100 focus:outline-none focus:ring-2 focus:ring-stone-400"
                          >
                            Save rewrite
                          </button>
                          {claim.verdict_status === "suggested" && role === "auditor" && (
                            <>
                              <button
                                type="button"
                                onClick={() => void handleSaveClaim(claim, "approve")}
                                className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                              >
                                Approve suggestion
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleSaveClaim(claim, "reject")}
                                className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-800"
                              >
                                Reject suggestion
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}
