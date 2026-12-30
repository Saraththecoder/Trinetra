import { useState, type FormEvent } from "react";
import { isSupabaseConfigured, supabase } from "../lib/supabase";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");
const LOCAL_DEMO_ENABLED =
  import.meta.env.VITE_LOCAL_DEMO_MODE === "true" &&
  import.meta.env.VITE_APP_ENV !== "production";

export function SignInScreen({
  onSignedIn,
  onDemoToken,
}: {
  onSignedIn: () => void;
  onDemoToken: (token: string) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleDemoLogin(role: "guide" | "auditor") {
    setError(null);
    setLoading(true);
    try {
      const resp = await fetch(`${API_BASE}/auth/local-demo-login?role=${role}`, {
        method: "POST",
      });
      if (!resp.ok) {
        setError(`Demo sign-in failed (${resp.status}). Is LOCAL_DEMO_MODE=true on the backend?`);
        return;
      }
      const data = (await resp.json()) as { access_token: string };
      onDemoToken(data.access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reach backend API.");
    } finally {
      setLoading(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setError(null);
    setLoading(true);
    try {
      const { error: authErr } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (authErr) {
        setError(authErr.message);
        return;
      }
      onSignedIn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <div className="rounded-xl border border-stone-200 bg-white p-6 shadow-sm">
        <h1 className="text-2xl font-bold tracking-tight text-stone-900">Trinetra</h1>
        <p className="mt-1 text-sm text-stone-600">
          Check tour guide scripts sentence by sentence before visitors hear them.
        </p>

        {LOCAL_DEMO_ENABLED && (
          <div className="mt-5 space-y-3 rounded-lg border border-amber-400 bg-amber-50 p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-amber-950">
              Guide Local Test Mode (fictional TEST DATA only)
            </p>
            <p className="text-xs text-amber-900">
              Open the guide script checker with fictional fixtures (no real history).
            </p>
            <div className="flex flex-col gap-2 sm:flex-row">
              <button
                type="button"
                disabled={loading}
                onClick={() => void handleDemoLogin("guide")}
                className="flex-1 rounded-md bg-stone-900 px-3 py-2 text-sm font-semibold text-white hover:bg-stone-800 disabled:opacity-60"
              >
                Enter as Guide
              </button>
            </div>
            {error && (
              <p role="alert" className="text-xs text-rose-800">
                {error}
              </p>
            )}
          </div>
        )}

        {!isSupabaseConfigured ? (
          !LOCAL_DEMO_ENABLED && (
            <div
              role="alert"
              className="mt-5 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950"
            >
              <p className="font-semibold">Supabase is not configured</p>
              <p className="mt-1">
                Copy <code>.env.example</code> to <code>.env</code> and set{" "}
                <code>VITE_SUPABASE_URL</code> and <code>VITE_SUPABASE_ANON_KEY</code>.
              </p>
            </div>
          )
        ) : (
          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-stone-800">
                Email
              </label>
              <input
                id="email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full rounded-md border border-stone-300 px-3 py-2 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-sm font-medium text-stone-800">
                Password
              </label>
              <input
                id="password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-md border border-stone-300 px-3 py-2 text-sm focus:border-stone-700 focus:outline-none focus:ring-2 focus:ring-stone-300"
              />
            </div>

            {error && (
              <p
                role="alert"
                className="rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-900"
              >
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-md bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-800 focus:outline-none focus:ring-2 focus:ring-stone-500 disabled:opacity-60"
            >
              {loading ? "Signing in..." : "Sign in"}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
