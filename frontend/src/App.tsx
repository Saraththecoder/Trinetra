import { useEffect, useState } from "react";
import { apiFetch, ApiError } from "./lib/api";
import { supabase } from "./lib/supabase";
import type { AuthMe, ScriptDetail } from "./types";
import { ExportScreen } from "./components/ExportScreen";
import { ScriptCheckerScreen } from "./components/ScriptCheckerScreen";
import { SharedScriptView } from "./components/SharedScriptView";
import { IntroVideoScreen } from "./components/IntroVideoScreen";
import { APP_LANGUAGES, LanguageScreen, type AppLanguage } from "./components/LanguageScreen";
import { SignInScreen } from "./components/SignInScreen";
import { SplashScreen } from "./components/SplashScreen";
import { VisitorQueryScreen } from "./components/VisitorQueryScreen";

type Mode = "visitor" | "guide";
type GuideTab = "check" | "export";
const SPLASH_SEEN_KEY = "trinetra_splash_seen_v1";
const LANG_KEY = "trinetra_lang_v1";

function readStoredLanguage(): AppLanguage | null {
  try {
    const val = localStorage.getItem(LANG_KEY);
    if (val && APP_LANGUAGES.some((l) => l.code === val)) {
      return val as AppLanguage;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

export default function App() {
  const [shareToken, setShareToken] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("share"),
  );
  const [showSplash, setShowSplash] = useState<boolean>(() => {
    if (new URLSearchParams(window.location.search).get("share")) return false;
    try {
      return sessionStorage.getItem(SPLASH_SEEN_KEY) !== "1";
    } catch {
      return true;
    }
  });
  const [language, setLanguage] = useState<AppLanguage | null>(readStoredLanguage);
  const [showLanguagePicker, setShowLanguagePicker] = useState<boolean>(
    () => !new URLSearchParams(window.location.search).get("share") && readStoredLanguage() === null,
  );
  const [showIntroVideo, setShowIntroVideo] = useState<boolean>(false);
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
    document.documentElement.lang = language ?? "en";
  }, [language]);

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

  function handleSplashDone() {
    try {
      sessionStorage.setItem(SPLASH_SEEN_KEY, "1");
    } catch {
      // ignore storage errors
    }
    setShowSplash(false);
  }

  function handleReplaySplash() {
    setShowSplash(true);
  }

  function handleSelectLanguage(lang: AppLanguage) {
    setLanguage(lang);
    try {
      localStorage.setItem(LANG_KEY, lang);
    } catch {
      // ignore storage errors
    }
    setShowLanguagePicker(false);
    setShowIntroVideo(true);
  }

  // Public visitor experience owns its own full-bleed heritage hero & bottom nav.
  if (!shareToken && mode === "visitor") {
    return (
      <>
        {showSplash && <SplashScreen onDone={handleSplashDone} />}
        {!showSplash && showLanguagePicker && (
          <LanguageScreen currentLanguage={language} onSelect={handleSelectLanguage} />
        )}
        {!showSplash && !showLanguagePicker && showIntroVideo && language && (
          <IntroVideoScreen
            language={language}
            onDone={() => setShowIntroVideo(false)}
            onChangeLanguage={() => {
              setShowIntroVideo(false);
              setShowLanguagePicker(true);
            }}
          />
        )}
        <VisitorQueryScreen
          language={language ?? "en"}
          isGuideSignedIn={Boolean(me)}
          onOpenGuide={() => setMode("guide")}
          onReplayIntro={handleReplaySplash}
          onWatchGuideVideo={() => {
            if (!language) {
              setShowLanguagePicker(true);
            } else {
              setShowIntroVideo(true);
            }
          }}
          onChangeLanguage={() => setShowLanguagePicker(true)}
          currentLanguageLabel={
            APP_LANGUAGES.find((l) => l.code === language)?.nativeName ?? "English"
          }
        />
      </>
    );
  }

  return (
    <div className="min-h-screen bg-[#f5eee0] text-[#172821]">
      {showTestBanner && (
        <div
          role="status"
          className="bg-[#f1d58c] px-4 py-1.5 text-center text-xs font-bold tracking-wide text-[#493206]"
        >
          TEST DATA — Fictional fixtures shown in guide test mode (<code>is_fixture=true</code>). Never real history.
        </div>
      )}

      <header className="border-b border-[#e5dac2] bg-[#fdfaf3]/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <button
            type="button"
            onClick={() => {
              if (shareToken) {
                window.history.replaceState({}, "", window.location.pathname);
                setShareToken(null);
              }
              setMode("visitor");
            }}
            className="flex items-center gap-2.5 text-left focus:outline-none focus:ring-2 focus:ring-[#c69a3f]/40 rounded-lg"
          >
            <span className="flex h-9 w-11 items-center justify-center overflow-hidden">
              <img
                src="/images/trinetra-eye.jpg"
                alt=""
                className="h-16 w-16 max-w-none object-contain mix-blend-multiply"
              />
            </span>
            <div>
              <span className="font-display block text-xl font-semibold leading-none tracking-tight text-[#133227]">
                Trinetra
              </span>
              <span className="mt-0.5 block text-[9px] font-semibold uppercase tracking-[0.22em] text-[#6d624d]">
                Heritage · History · Tradition
              </span>
            </div>
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                if (shareToken) {
                  window.history.replaceState({}, "", window.location.pathname);
                  setShareToken(null);
                }
                setMode("visitor");
              }}
              className="trinetra-pill-btn rounded-full border border-[#dfd3b8] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#133227] hover:bg-[#f4ebd8]"
            >
              Visitor home
            </button>
            {me && (
              <button
                type="button"
                onClick={() => void handleSignOut()}
                className="trinetra-pill-btn rounded-full border border-[#dfd3b8] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#133227] hover:bg-[#f4ebd8]"
              >
                Sign out
              </button>
            )}
          </div>
        </div>

        {mode === "guide" && me && !shareToken && (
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
                    ? "border-[#133227] text-[#133227]"
                    : "border-transparent text-[#6d624d] hover:text-[#133227]"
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

        {!shareToken && mode === "guide" && (!token || !me) && (
          <>
            {authError && (
              <div role="alert" className="mx-auto mb-4 max-w-md rounded-xl border border-rose-300 bg-rose-50 px-4 py-2 text-sm text-rose-900">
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
