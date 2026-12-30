import { useEffect, useState } from "react";
import { apiFetch, ApiError } from "./lib/api";
import { supabase } from "./lib/supabase";
import type { AuthMe, ScriptDetail } from "./types";
import { ExportScreen } from "./components/ExportScreen";
import { ScriptCheckerScreen } from "./components/ScriptCheckerScreen";
import { SharedScriptView } from "./components/SharedScriptView";
import { SignInScreen } from "./components/SignInScreen";
import { VisitorQueryScreen } from "./components/VisitorQueryScreen";

type Mode = "visitor" | "guide";
type GuideTab = "check" | "export";

export default function App() {
  const [shareToken, setShareToken] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("share"),
  );
  const [mode, setMode] = useState<Mode>("visitor");
  const [token, setToken] = useState<string | null>(null);
  const [me, setMe] = useState<AuthMe | null>(null);
  const [guideTab, setGuideTab] = useState<GuideTab>("check");
  const [authError, setAuthError] = useState<string | null>(null);
  const [hasFixtureBanner, setHasFixtureBanner] = useState(false);

  async function loadProfile(accessToken: string) {
    setToken(accessToken);
    try {
      const profile = await apiFetch<AuthMe>("/auth/me", accessToken);
      setMe(profile);
      setAuthError(null);
      setMode("guide");
    } catch (err) {
      setAuthError(err instanceof ApiError ? err.message : "Could not load account profile.");
      setMe(null);
    }
  }

  async function syncSession() {
    if (!supabase) return;
    const { data } = await supabase.auth.getSession();
    const accessToken = data.session?.access_token ?? null;
    if (!accessToken) {
      setToken(null);
      setMe(null);
      return;
    }
    await loadProfile(accessToken);
  }

  useEffect(() => {
    void syncSession();
    if (!supabase) return;
    const { data: sub } = supabase.auth.onAuthStateChange(() => {
      void syncSession();
    });
    return () => sub.subscription.unsubscribe();
  }, []);

  async function handleSignOut() {
    if (supabase) await supabase.auth.signOut();
    setToken(null);
    setMe(null);
    setHasFixtureBanner(false);
    setMode("visitor");
  }

  function handleScriptChange(script: ScriptDetail | null) {
    if (script?.test_data || script?.has_fixture_evidence) {
      setHasFixtureBanner(true);
    }
  }

  const showTestBanner =
    hasFixtureBanner || (mode === "guide" && Boolean(me?.fixtures_allowed));

  return (
    <div className="min-h-screen bg-stone-50">
      {showTestBanner && (
        <div
          role="status"
          className="bg-amber-300 px-4 py-1.5 text-center text-xs font-bold tracking-wide text-amber-950"
        >
          TEST DATA — Fictional fixtures shown in guide test mode (<code>is_fixture=true</code>). Never real history.
        </div>
      )}

      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <button
              type="button"
              onClick={() => setMode("visitor")}
              className="text-left text-xl font-bold tracking-tight text-stone-900 focus:outline-none focus:ring-2 focus:ring-stone-300"
            >
              Trinetra
            </button>
            <p className="text-xs text-stone-600">
              Heritage sites, history &amp; local tradition · Auto-checked, not human reviewed
            </p>
          </div>

          <div className="flex items-center gap-2">
            {mode === "visitor" ? (
              <button
                type="button"
                onClick={() => setMode("guide")}
                className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-800 hover:bg-stone-100 focus:outline-none focus:ring-2 focus:ring-stone-400"
              >
                {me ? "Guide script checker" : "Guide sign in"}
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => setMode("visitor")}
                  className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-800 hover:bg-stone-100"
                >
                  Visitor query
                </button>
                {me && (
                  <button
                    type="button"
                    onClick={() => void handleSignOut()}
                    className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-800 hover:bg-stone-100"
                  >
                    Sign out
                  </button>
                )}
              </>
            )}
          </div>
        </div>

        {mode === "guide" && me && (
          <nav aria-label="Guide navigation" className="mx-auto flex max-w-4xl gap-1 px-4">
            {(
              [
                ["check", "Check script"],
                ["export", "Export script"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setGuideTab(id)}
                aria-current={guideTab === id ? "page" : undefined}
                className={`border-b-2 px-3 py-2 text-sm font-medium focus:outline-none ${
                  guideTab === id
                    ? "border-stone-900 text-stone-900"
                    : "border-transparent text-stone-600 hover:text-stone-900"
                }`}
              >
                {label}
              </button>
            ))}
          </nav>
        )}
      </header>

      <main className="mx-auto max-w-4xl px-4 py-6">
        {shareToken && (
          <SharedScriptView
            token={shareToken}
            onBack={() => {
              window.history.replaceState({}, "", window.location.pathname);
              setShareToken(null);
              setMode("visitor");
            }}
          />
        )}

        {!shareToken && mode === "visitor" && <VisitorQueryScreen />}

        {!shareToken && mode === "guide" && (!token || !me) && (
          <>
            {authError && (
              <div role="alert" className="mx-auto mb-4 max-w-md rounded border border-rose-300 bg-rose-50 px-4 py-2 text-sm text-rose-900">
                {authError}
              </div>
            )}
            <SignInScreen
              onSignedIn={() => void syncSession()}
              onDemoToken={(tok) => void loadProfile(tok)}
            />
          </>
        )}

        {!shareToken && mode === "guide" && token && me && (
          <>
            {guideTab === "check" && (
              <ScriptCheckerScreen
                token={token}
                role={me.role}
                defaultSiteId={me.site_id ?? "tiruvannamalai"}
                onScriptChange={handleScriptChange}
              />
            )}
            {guideTab === "export" && <ExportScreen token={token} />}
          </>
        )}
      </main>
    </div>
  );
}
