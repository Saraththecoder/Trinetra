import { useEffect, useState } from "react";
import { apiFetch, apiFetchText, ApiError } from "../lib/api";
import type { ScriptSummary } from "../types";

export function ExportScreen({ token }: { token: string }) {
  const [scripts, setScripts] = useState<ScriptSummary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [format, setFormat] = useState<"markdown" | "txt" | "json">("markdown");
  const [preview, setPreview] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void apiFetch<{ scripts: ScriptSummary[] }>("/guide/scripts", token)
      .then((d) => {
        const approved = d.scripts.filter((s) => s.status === "approved");
        setScripts(approved);
        if (approved.length > 0 && !selectedId) setSelectedId(approved[0].id);
      })
      .catch(() => setError("Could not load approved scripts."));
  }, [token]);

  async function handlePreview() {
    if (!selectedId) return;
    setError(null);
    try {
      const text = await apiFetchText(
        `/guide/scripts/${selectedId}/export?format=${format}`,
        token,
      );
      setPreview(text);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Export failed.");
    }
  }

  function handleDownload() {
    if (!preview || !selectedId) return;
    const ext = format === "markdown" ? "md" : format;
    const blob = new Blob([preview], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `trinetra-${selectedId}.${ext}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4 sm:p-6">
      <h2 className="text-lg font-semibold text-stone-900">Export approved script</h2>
      <p className="mt-1 text-sm text-stone-600">
        Only approved scripts (with zero unresolved LLM suggestions) can be exported.
      </p>

      {scripts.length === 0 ? (
        <p className="mt-4 text-sm text-stone-600">No approved scripts available yet.</p>
      ) : (
        <div className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="export-script" className="block text-xs font-medium text-stone-700">
                Approved script
              </label>
              <select
                id="export-script"
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
                className="mt-1 w-full rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm"
              >
                {scripts.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} {s.test_data ? "(TEST DATA)" : ""}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="export-format" className="block text-xs font-medium text-stone-700">
                Format
              </label>
              <select
                id="export-format"
                value={format}
                onChange={(e) => setFormat(e.target.value as "markdown" | "txt" | "json")}
                className="mt-1 w-full rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm"
              >
                <option value="markdown">Markdown (.md)</option>
                <option value="txt">Plain text (.txt)</option>
                <option value="json">JSON (.json)</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void handlePreview()}
              className="rounded-md bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-800"
            >
              Preview export
            </button>
            {preview && (
              <button
                type="button"
                onClick={handleDownload}
                className="rounded-md border border-stone-700 bg-white px-4 py-2 text-sm font-semibold text-stone-900 hover:bg-stone-100"
              >
                Download
              </button>
            )}
          </div>

          {error && (
            <p role="alert" className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-900">
              {error}
            </p>
          )}

          {preview && (
            <pre className="max-h-96 overflow-auto rounded-lg border border-stone-200 bg-stone-50 p-4 text-xs text-stone-900">
              {preview}
            </pre>
          )}
        </div>
      )}
    </section>
  );
}
