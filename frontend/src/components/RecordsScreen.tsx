import { useEffect, useState, type FormEvent } from "react";
import { apiFetch, ApiError } from "../lib/api";
import type { ImportResult, RecordHistoryEntry, RecordItem, UserRole } from "../types";
import { LabelBadge } from "./LabelBadge";

interface Props {
  token: string;
  role: UserRole;
  onTestDataDetected: (hasFixtures: boolean) => void;
}

export function RecordsScreen({ token, role, onTestDataDetected }: Props) {
  const [records, setRecords] = useState<RecordItem[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  const [history, setHistory] = useState<RecordHistoryEntry[]>([]);
  const [reviewNote, setReviewNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function loadRecords() {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (role === "auditor" && statusFilter) params.set("status", statusFilter);
      const q = params.toString() ? `?${params.toString()}` : "";
      const data = await apiFetch<{ records: RecordItem[]; test_data: boolean }>(
        `/records${q}`,
        token,
      );
      setRecords(data.records);
      onTestDataDetected(data.test_data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load records.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadRecords();
  }, [token, statusFilter]);

  async function handleImport(e: FormEvent) {
    e.preventDefault();
    if (!csvFile) return;
    setError(null);
    setMessage(null);
    setImportResult(null);
    const form = new FormData();
    form.append("file", csvFile);
    try {
      const res = await apiFetch<ImportResult>(
        "/records/import?site_id=tiruvannamalai&language=en",
        token,
        { method: "POST", body: form },
      );
      setImportResult(res);
      setMessage(`Imported ${res.accepted_count} draft record(s).`);
      setCsvFile(null);
      void loadRecords();
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        if (err.details.length > 0) {
          setImportResult({
            batch_id: "",
            manifest_verified: false,
            file_sha256: "",
            row_count: 0,
            accepted_count: 0,
            rejected_count: err.details.length,
            record_ids: [],
            errors: err.details.map((d) => ({
              row: d.row ?? 0,
              field: d.field ?? "file",
              message: d.message ?? d.msg ?? "Invalid",
            })),
          });
        }
      } else {
        setError("CSV import failed.");
      }
    }
  }

  async function handleReview(recordId: string, action: "approve" | "reject" | "supersede") {
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/records/${recordId}/review`, token, {
        method: "POST",
        body: JSON.stringify({ action, note: reviewNote || undefined }),
      });
      setMessage(`Record marked as ${action === "approve" ? "reviewed" : `${action}d`}.`);
      setReviewNote("");
      void loadRecords();
      if (historyFor === recordId) {
        void handleLoadHistory(recordId);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Review failed.");
    }
  }

  async function handleLoadHistory(recordId: string) {
    setHistoryFor(recordId);
    setHistory([]);
    try {
      const data = await apiFetch<{ history: RecordHistoryEntry[] }>(
        `/records/${recordId}/history`,
        token,
      );
      setHistory(data.history);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load history.");
    }
  }

  return (
    <div className="space-y-6">
      {role === "auditor" && (
        <section className="rounded-xl border border-stone-200 bg-white p-4 sm:p-6">
          <h2 className="text-lg font-semibold text-stone-900">Import records (CSV)</h2>
          <p className="mt-1 text-sm text-stone-600">
            Required columns: <code>site_id, language, record_ref, label, claim_text, source_name, excerpt, licence</code> (plus <code>source_url</code> or <code>archive_ref</code>). Imported rows enter as drafts for auditor review.
          </p>
          <form onSubmit={handleImport} className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
            <div>
              <label htmlFor="csv-upload" className="block text-xs font-medium text-stone-700">
                CSV file
              </label>
              <input
                id="csv-upload"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
                className="mt-1 block w-full text-sm text-stone-700 file:mr-3 file:rounded file:border file:border-stone-300 file:bg-stone-100 file:px-3 file:py-1.5 file:text-xs file:font-semibold"
              />
            </div>
            <button
              type="submit"
              disabled={!csvFile}
              className="rounded-md bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-800 disabled:opacity-50"
            >
              Upload &amp; validate
            </button>
          </form>

          {importResult && (
            <div className="mt-4 rounded-md border border-stone-200 bg-stone-50 p-3 text-xs">
              {importResult.batch_id && (
                <p>
                  Accepted: <strong>{importResult.accepted_count}</strong> | Rejected:{" "}
                  <strong>{importResult.rejected_count}</strong> | Manifest verified:{" "}
                  <strong>{importResult.manifest_verified ? "Yes" : "No"}</strong>
                </p>
              )}
              {importResult.errors.length > 0 && (
                <ul className="mt-2 list-disc pl-4 text-rose-800">
                  {importResult.errors.map((er, i) => (
                    <li key={i}>
                      Row {er.row} (<code>{er.field}</code>): {er.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>
      )}

      <section className="rounded-xl border border-stone-200 bg-white p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-stone-900">Records ({records.length})</h2>
          {role === "auditor" && (
            <div className="flex items-center gap-2">
              <label htmlFor="status-filter" className="text-xs font-medium text-stone-700">
                Status
              </label>
              <select
                id="status-filter"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-md border border-stone-300 bg-white px-2.5 py-1 text-sm"
              >
                <option value="">All</option>
                <option value="draft">Draft</option>
                <option value="reviewed">Reviewed</option>
                <option value="rejected">Rejected</option>
                <option value="superseded">Superseded</option>
              </select>
            </div>
          )}
        </div>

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

        {role === "auditor" && (
          <div className="mt-3">
            <label htmlFor="review-note" className="block text-xs font-medium text-stone-700">
              Review note (applied to next approve/reject action)
            </label>
            <input
              id="review-note"
              value={reviewNote}
              onChange={(e) => setReviewNote(e.target.value)}
              placeholder="Optional note for audit trail"
              className="mt-1 w-full rounded-md border border-stone-300 px-3 py-1.5 text-sm sm:max-w-md"
            />
          </div>
        )}

        {loading ? (
          <p className="mt-4 text-sm text-stone-600">Loading records...</p>
        ) : records.length === 0 ? (
          <p className="mt-4 text-sm text-stone-600">No records found.</p>
        ) : (
          <div className="mt-4 space-y-3">
            {records.map((rec) => (
              <article key={rec.id} className="rounded-lg border border-stone-200 bg-stone-50 p-4 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-stone-900">
                      {rec.record_ref} v{rec.version}
                    </span>
                    <LabelBadge label={rec.label} />
                    <span className="rounded border border-stone-300 bg-white px-2 py-0.5 text-xs">
                      {rec.status}
                    </span>
                    {rec.is_fixture && (
                      <span className="rounded border border-amber-500 bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-950">
                        TEST DATA
                      </span>
                    )}
                  </div>
                  <span className="text-xs text-stone-600">
                    {rec.site_id} / {rec.language}
                  </span>
                </div>

                <p className="mt-2 font-medium text-stone-900">{rec.claim_text}</p>
                <p className="mt-1 text-xs italic text-stone-700">&ldquo;{rec.excerpt}&rdquo;</p>
                <p className="mt-1 break-all text-xs text-stone-600">
                  Source: {rec.source_name} ({rec.source_url ?? rec.archive_ref ?? "—"}) | Licence:{" "}
                  {rec.licence} | Reviewer: {rec.reviewer ?? "pending"} | SHA-256:{" "}
                  <code>{rec.sha256.slice(0, 16)}...</code>
                </p>

                {role === "auditor" && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {rec.status !== "reviewed" && (
                      <button
                        type="button"
                        onClick={() => void handleReview(rec.id, "approve")}
                        className="rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        Approve
                      </button>
                    )}
                    {rec.status !== "rejected" && (
                      <button
                        type="button"
                        onClick={() => void handleReview(rec.id, "reject")}
                        className="rounded bg-rose-700 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-800"
                      >
                        Reject
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleLoadHistory(rec.id)}
                      className="rounded border border-stone-400 bg-white px-3 py-1 text-xs font-semibold text-stone-800 hover:bg-stone-100"
                    >
                      History
                    </button>
                  </div>
                )}

                {historyFor === rec.id && (
                  <div className="mt-3 rounded border border-stone-300 bg-white p-3 text-xs">
                    <p className="font-semibold text-stone-700">Audit history</p>
                    {history.length === 0 ? (
                      <p className="mt-1 text-stone-500">No history entries yet.</p>
                    ) : (
                      <ul className="mt-1 space-y-1">
                        {history.map((h) => (
                          <li key={h.id}>
                            <strong>{h.action}</strong> — {h.created_at}
                            {h.note ? ` (${h.note})` : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
