import { useEffect, useRef, useState } from "react";

interface SplashScreenProps {
  onDone: () => void;
}

export function SplashScreen({ onDone }: SplashScreenProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [muted, setMuted] = useState(true);
  const finishedRef = useRef(false);

  function finish() {
    if (finishedRef.current) return;
    finishedRef.current = true;
    setLeaving(true);
    window.setTimeout(onDone, 360);
  }

  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      onDone();
      return;
    }
    const video = videoRef.current;
    if (video) {
      void video.play().catch(() => {
        finish();
      });
    }
    const cap = window.setTimeout(finish, 12000);
    return () => window.clearTimeout(cap);
  }, []);

  function toggleSound() {
    const video = videoRef.current;
    if (!video) return;
    const next = !muted;
    video.muted = next;
    setMuted(next);
  }

  return (
    <div
      role="dialog"
      aria-label="Trinetra intro splash screen"
      className={`fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#f6efe2] transition-opacity duration-[360ms] ${
        leaving ? "pointer-events-none opacity-0" : "opacity-100"
      }`}
      style={{ transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)" }}
    >
      {/* Subtle heritage backdrop framing the 9:16 card on wide screens */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 hidden bg-cover bg-bottom bg-no-repeat opacity-45 sm:block"
        style={{ backgroundImage: "url('/images/hero-panorama.jpg')" }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 hidden bg-[#f6efe2]/60 sm:block"
      />

      {/* Centered 9:16 portrait splash frame (uses object-contain so 16:9 wordmark is never clipped) */}
      <div className="relative z-10 flex h-full w-full items-center justify-center sm:h-auto sm:max-w-[420px] sm:p-4">
        <div className="flex h-full w-full items-center justify-center overflow-hidden bg-[#f6efe2] sm:aspect-[9/16] sm:max-h-[82vh] sm:rounded-3xl sm:border sm:border-[#e3d6bb] sm:shadow-[0_24px_60px_-20px_rgba(32,24,10,0.35)]">
          <video
            ref={videoRef}
            src="/videos/splashscreen.mp4?v=2"
            poster="/images/hero-panorama.jpg"
            autoPlay
            muted={muted}
            playsInline
            preload="auto"
            onEnded={finish}
            onError={finish}
            className="h-full w-full bg-[#f6efe2] object-contain"
          />
        </div>
      </div>

      {/* Discreet bottom controls (44px+ touch targets) */}
      <div className="fixed inset-x-0 bottom-5 z-20 mx-auto flex max-w-[460px] items-center justify-between px-4">
        <button
          type="button"
          onClick={toggleSound}
          aria-label={muted ? "Unmute temple bell sound" : "Mute sound"}
          className="trinetra-pill-btn inline-flex h-11 items-center gap-2 rounded-full border border-[#dfd2b6] bg-[#fdfaf3]/95 px-4 text-xs font-semibold text-[#172821] shadow-md backdrop-blur-sm hover:bg-white focus:outline-none focus:ring-2 focus:ring-[#c69a3f]/50"
        >
          {muted ? (
            <svg className="h-4 w-4 text-[#6d624d]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" d="M11 5L6 9H2v6h4l5 4V5zM23 9l-6 6m0-6l6 6" />
            </svg>
          ) : (
            <svg className="h-4 w-4 text-[#133227]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" d="M11 5L6 9H2v6h4l5 4V5zm4.54 3.46a5 5 0 010 7.07m2.83-9.9a9 9 0 010 12.73" />
            </svg>
          )}
          <span>{muted ? "Sound off" : "Sound on"}</span>
        </button>

        <button
          type="button"
          onClick={finish}
          className="trinetra-pill-btn inline-flex h-11 items-center gap-1.5 rounded-full bg-[#133227] px-5 text-xs font-semibold text-white shadow-md hover:bg-[#1b4436] focus:outline-none focus:ring-2 focus:ring-[#133227]/40"
        >
          <span>Skip</span>
          <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.4} aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
          </svg>
        </button>
      </div>
    </div>
  );
}
