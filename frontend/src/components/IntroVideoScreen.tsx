import { useEffect, useRef, useState } from "react";
import { APP_LANGUAGES, type AppLanguage } from "./LanguageScreen";

interface IntroVideoScreenProps {
  language: AppLanguage;
  onDone: () => void;
  onChangeLanguage: () => void;
}

const VIDEO_LABELS: Record<AppLanguage, { skip: string; soundOn: string; soundOff: string; replay: string; changeLang: string }> = {
  en: { skip: "Start", soundOn: "Sound on", soundOff: "Tap for sound", replay: "Replay", changeLang: "Language" },
  ta: { skip: "தொடங்கு", soundOn: "ஒலி", soundOff: "ஒலியைத் திற", replay: "மீண்டும்", changeLang: "மொழி" },
  hi: { skip: "शुरू करें", soundOn: "आवाज़", soundOff: "आवाज़ खोलें", replay: "फिर से", changeLang: "भाषा" },
  te: { skip: "ప్రారంభించు", soundOn: "ధ్వని", soundOff: "ధ్వని వినండి", replay: "మళ్లీ", changeLang: "భాష" },
  kn: { skip: "ಪ್ರಾರಂಭಿಸಿ", soundOn: "ಧ್ವನಿ", soundOff: "ಧ್ವನಿ ಆನ್", replay: "ಮತ್ತೆ", changeLang: "ಭಾಷೆ" },
};

export function IntroVideoScreen({
  language,
  onDone,
  onChangeLanguage,
}: IntroVideoScreenProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [muted, setMuted] = useState(false);
  const [loading, setLoading] = useState(true);
  const finishedRef = useRef(false);
  const langMeta = APP_LANGUAGES.find((l) => l.code === language) ?? APP_LANGUAGES[0];
  const ui = VIDEO_LABELS[language] ?? VIDEO_LABELS.en;
  const videoSrc = `/videos/intro-${language}.mp4?v=2`;

  function finish() {
    if (finishedRef.current) return;
    finishedRef.current = true;
    setLeaving(true);
    window.setTimeout(onDone, 320);
  }

  useEffect(() => {
    finishedRef.current = false;
    setLeaving(false);
    setLoading(true);
    const video = videoRef.current;
    if (!video) return;

    video.currentTime = 0;
    video.muted = false;
    setMuted(false);

    // Attempt unmuted playback first (triggered by the user's language tap).
    void video.play().catch(() => {
      video.muted = true;
      setMuted(true);
      void video.play().catch(() => {
        // Autoplay completely blocked — keep Skip button available, never crash.
      });
    });

    const cap = window.setTimeout(finish, 18000);
    return () => window.clearTimeout(cap);
  }, [language]);

  function toggleSound() {
    const video = videoRef.current;
    if (!video) return;
    const next = !muted;
    video.muted = next;
    setMuted(next);
    if (!next && video.paused) {
      void video.play().catch(() => {});
    }
  }

  function handleReplay() {
    const video = videoRef.current;
    if (!video) return;
    finishedRef.current = false;
    video.currentTime = 0;
    void video.play().catch(() => {});
  }

  return (
    <div
      role="dialog"
      aria-label={`Trinetra 4-label guide in ${langMeta.englishName}`}
      className={`fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#f6efe2] transition-opacity duration-300 ${
        leaving ? "pointer-events-none opacity-0" : "opacity-100"
      }`}
      style={{ transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)" }}
    >
      {/* Subtle misty parchment side backdrop on tablet/desktop */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 hidden bg-cover bg-bottom bg-no-repeat opacity-50 sm:block"
        style={{ backgroundImage: "url('/images/hero-panorama.jpg')" }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 hidden bg-[#f6efe2]/55 sm:block"
      />

      {/* Top controls */}
      <div className="fixed inset-x-0 top-4 z-20 mx-auto flex max-w-[460px] items-center justify-between px-4">
        <button
          type="button"
          onClick={onChangeLanguage}
          className="trinetra-pill-btn inline-flex h-10 items-center gap-1.5 rounded-full border border-[#dfd2b6] bg-[#fdfaf3]/92 px-3.5 text-xs font-semibold text-[#172821] shadow-sm backdrop-blur-sm hover:bg-white focus:outline-none focus:ring-2 focus:ring-[#c69a3f]/50"
        >
          <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.2} aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
          </svg>
          <span>{ui.changeLang} · {langMeta.nativeName}</span>
        </button>

        <button
          type="button"
          onClick={handleReplay}
          aria-label={ui.replay}
          className="trinetra-pill-btn flex h-10 w-10 items-center justify-center rounded-full border border-[#dfd2b6] bg-[#fdfaf3]/92 text-[#172821] shadow-sm backdrop-blur-sm hover:bg-white focus:outline-none focus:ring-2 focus:ring-[#c69a3f]/50"
        >
          <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h5M20 12a8 8 0 11-2.34-5.66L20 9" />
          </svg>
        </button>
      </div>

      {/* 9:16 portrait video container — edge-to-edge on phone, framed reel card on desktop */}
      <div className="trinetra-enter relative z-10 flex h-full w-full items-center justify-center sm:h-auto sm:max-w-[420px] sm:p-4">
        {loading && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center"
          >
            <span className="h-10 w-10 animate-spin rounded-full border-2 border-[#e3cfa3] border-t-[#133227]" />
          </div>
        )}
        <video
          key={videoSrc}
          ref={videoRef}
          src={videoSrc}
          poster="/images/hero-panorama.jpg"
          autoPlay
          muted={muted}
          playsInline
          preload="auto"
          onCanPlay={() => setLoading(false)}
          onPlaying={() => setLoading(false)}
          onWaiting={() => setLoading(true)}
          onEnded={finish}
          onError={finish}
          className="h-full w-full bg-[#f6efe2] object-contain sm:aspect-[9/16] sm:max-h-[82vh] sm:rounded-3xl sm:border sm:border-[#e3d6bb] sm:object-cover sm:shadow-[0_24px_60px_-20px_rgba(32,24,10,0.35)]"
        />
      </div>

      {/* Bottom controls (44px+ touch targets) */}
      <div className="fixed inset-x-0 bottom-5 z-20 mx-auto flex max-w-[460px] items-center justify-between px-4">
        <button
          type="button"
          onClick={toggleSound}
          aria-label={muted ? ui.soundOff : ui.soundOn}
          className="trinetra-pill-btn inline-flex h-11 items-center gap-2 rounded-full border border-[#dfd2b6] bg-[#fdfaf3]/95 px-4 text-xs font-semibold text-[#172821] shadow-md backdrop-blur-sm hover:bg-white focus:outline-none focus:ring-2 focus:ring-[#c69a3f]/50"
        >
          {muted ? (
            <svg className="h-4 w-4 text-[#9b3328]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" d="M11 5L6 9H2v6h4l5 4V5zM23 9l-6 6m0-6l6 6" />
            </svg>
          ) : (
            <svg className="h-4 w-4 text-[#133227]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" d="M11 5L6 9H2v6h4l5 4V5zm4.54 3.46a5 5 0 010 7.07m2.83-9.9a9 9 0 010 12.73" />
            </svg>
          )}
          <span>{muted ? ui.soundOff : ui.soundOn}</span>
        </button>

        <button
          type="button"
          onClick={finish}
          className="trinetra-pill-btn inline-flex h-11 items-center gap-1.5 rounded-full bg-[#133227] px-5 text-xs font-semibold text-white shadow-md hover:bg-[#1b4436] focus:outline-none focus:ring-2 focus:ring-[#133227]/40"
        >
          <span>{ui.skip}</span>
          <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.4} aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
          </svg>
        </button>
      </div>
    </div>
  );
}
