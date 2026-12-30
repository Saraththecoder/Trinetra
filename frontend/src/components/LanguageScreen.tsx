import { useState } from "react";

export type AppLanguage = "en" | "ta" | "hi" | "te" | "kn";

export interface LanguageOption {
  code: AppLanguage;
  nativeName: string;
  englishName: string;
  greeting: string;
}

export const APP_LANGUAGES: readonly LanguageOption[] = [
  { code: "en", nativeName: "English", englishName: "English", greeting: "Welcome" },
  { code: "ta", nativeName: "தமிழ்", englishName: "Tamil", greeting: "வணக்கம்" },
  { code: "hi", nativeName: "हिन्दी", englishName: "Hindi", greeting: "नमस्ते" },
  { code: "te", nativeName: "తెలుగు", englishName: "Telugu", greeting: "నమస్కారం" },
  { code: "kn", nativeName: "ಕನ್ನಡ", englishName: "Kannada", greeting: "ನಮಸ್ಕಾರ" },
];

interface LanguageScreenProps {
  currentLanguage?: AppLanguage | null;
  onSelect: (lang: AppLanguage) => void;
}

export function LanguageScreen({ currentLanguage, onSelect }: LanguageScreenProps) {
  const [selected, setSelected] = useState<AppLanguage | null>(currentLanguage ?? null);
  const [leaving, setLeaving] = useState(false);

  function handlePick(code: AppLanguage) {
    setSelected(code);
    setLeaving(true);
    window.setTimeout(() => onSelect(code), 240);
  }

  return (
    <div
      role="dialog"
      aria-label="Choose your language"
      className={`fixed inset-0 z-40 flex items-center justify-center overflow-y-auto bg-[#f6efe2] px-4 py-8 transition-opacity duration-200 ${
        leaving ? "pointer-events-none opacity-0" : "opacity-100"
      }`}
      style={{ transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)" }}
    >
      {/* Subtle misty heritage panorama backdrop */}
      <div
        aria-hidden="true"
        className="trinetra-hero-bg pointer-events-none fixed inset-0 bg-cover bg-bottom bg-no-repeat opacity-75"
        style={{ backgroundImage: "url('/images/hero-panorama.jpg')" }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{
          background:
            "linear-gradient(180deg, rgba(246,239,226,0.72) 0%, rgba(246,239,226,0.52) 50%, rgba(246,239,226,0.92) 100%)",
        }}
      />

      <div className="trinetra-enter relative z-10 w-full max-w-[460px] sm:max-w-[700px] lg:max-w-[820px]">
        {/* Brand header */}
        <div className="flex flex-col items-center text-center">
          <span className="flex h-12 w-16 items-center justify-center overflow-hidden">
            <img
              src="/images/trinetra-eye.jpg"
              alt=""
              className="h-28 w-28 max-w-none object-contain mix-blend-multiply"
            />
          </span>
          <h1 className="font-display text-[32px] font-semibold leading-tight tracking-tight text-[#112d23] sm:text-[36px]">
            Choose your language
          </h1>
          <p className="mt-1.5 text-[12.5px] font-medium text-[#5a503f]">
            மொழி · भाषा · భాష · ಭಾಷೆ
          </p>
          <div className="mt-3 h-[3px] w-12 rounded-full bg-[#cf9f3d]" aria-hidden="true" />
        </div>

        {/* 5 large thumb-friendly language options — responsive 1/2/3 col grid */}
        <div className="mt-6 grid grid-cols-1 gap-2.5 sm:grid-cols-2 sm:gap-3 lg:grid-cols-3" role="list">
          {APP_LANGUAGES.map((lang, idx) => {
            const active = selected === lang.code;
            return (
              <button
                key={lang.code}
                type="button"
                role="listitem"
                style={{ animationDelay: `${Math.min(idx * 40, 200)}ms` }}
                onClick={() => handlePick(lang.code)}
                className={`trinetra-pill-btn trinetra-enter flex min-h-[64px] w-full items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-left shadow-[0_8px_22px_-16px_rgba(42,32,16,0.28)] focus:outline-none focus:ring-2 focus:ring-[#c69a3f]/50 ${
                  active
                    ? "border-[#133227] bg-[#e3f1ea] text-[#112d23]"
                    : "border-[#e3d7be] bg-[#fdfaf3]/95 text-[#172821] hover:border-[#c8b282] hover:bg-white"
                }`}
              >
                <div className="flex items-center gap-3.5">
                  <span
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border text-sm font-bold ${
                      active
                        ? "border-[#133227] bg-[#133227] text-white"
                        : "border-[#e3cfa3] bg-[#f7efda] text-[#5e4512]"
                    }`}
                    aria-hidden="true"
                  >
                    {lang.code.toUpperCase()}
                  </span>
                  <div>
                    <p className="text-[18px] font-semibold leading-snug text-[#13241d]">
                      {lang.nativeName}
                    </p>
                    <p className="text-xs font-medium text-[#635a4a]">
                      {lang.greeting}
                      {lang.code !== "en" ? ` · ${lang.englishName}` : ""}
                    </p>
                  </div>
                </div>

                <span className="flex shrink-0 items-center gap-2 text-[#133227]">
                  <svg
                    className="h-5 w-5 opacity-75"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={1.9}
                    aria-hidden="true"
                  >
                    {active ? (
                      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                    ) : (
                      <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                    )}
                  </svg>
                </span>
              </button>
            );
          })}
        </div>

        <p className="mt-5 text-center text-[11.5px] text-[#5c5343]">
          Tap your language to hear how Trinetra&apos;s 4 labels work.
        </p>
      </div>
    </div>
  );
}
