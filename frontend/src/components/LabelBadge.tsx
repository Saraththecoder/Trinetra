import type { SummaryLabel } from "../types";

const META: Record<
  SummaryLabel,
  { text: string; classes: string; path: string }
> = {
  documented: {
    text: "Has proof",
    classes: "bg-emerald-50 text-emerald-900 border-emerald-300",
    // Check-circle icon
    path: "M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z",
  },
  local_tradition: {
    text: "People's story",
    classes: "bg-indigo-50 text-indigo-900 border-indigo-300",
    // Book-open icon
    path: "M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253",
  },
  conflicts_with_record: {
    text: "Records say different",
    classes: "bg-rose-50 text-rose-900 border-rose-300",
    // Alert-triangle icon
    path: "M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z",
  },
  unverified: {
    text: "We don't know",
    classes: "bg-amber-50 text-amber-950 border-amber-300",
    // Question-circle icon
    path: "M9.879 7.519c1.171-1.025 3.071-1.025 4.242 0 1.172 1.025 1.172 2.687 0 3.712-.203.179-.43.326-.67.442-.745.361-1.45.999-1.45 1.827v.75M12 17.25h.008v.008H12v-.008zM21 12a9 9 0 11-18 0 9 9 0 0118 0z",
  },
  mixed: {
    text: "Mixed",
    classes: "bg-stone-100 text-stone-900 border-stone-400",
    // Layers icon
    path: "M6.429 9.75L2.25 12l4.179 2.25m0-4.5l5.571 3 5.571-3m-11.142 0L2.25 7.5 12 2.25l9.75 5.25-4.179 2.25m0 0L21.75 12l-4.179 2.25m0 0l4.179 2.25L12 21.75 2.25 16.5l4.179-2.25m11.142 0l-5.571 3-5.571-3",
  },
};

export function LabelBadge({ label }: { label: SummaryLabel }) {
  const m = META[label] ?? META.unverified;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-0.5 text-xs font-semibold ${m.classes}`}
    >
      <svg
        className="h-3.5 w-3.5 shrink-0"
        fill="none"
        viewBox="0 0 24 24"
        stroke="currentColor"
        strokeWidth={2}
        aria-hidden="true"
      >
        <path strokeLinecap="round" strokeLinejoin="round" d={m.path} />
      </svg>
      <span>{m.text}</span>
    </span>
  );
}
