"""Text normalization, entity/date/number extraction, and code-level comparison."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_STOPWORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "as", "is", "was", "were", "are", "be",
        "been", "being", "that", "this", "these", "those", "it", "its", "not",
        "has", "have", "had", "do", "does", "did", "during", "under", "over",
        "according", "local", "test", "data",
    }
)

_NON_NAME_CAPS = frozenset(
    {
        "the", "a", "an", "in", "on", "at", "to", "for", "of", "with", "by",
        "from", "as", "it", "this", "these", "that", "those", "and", "but",
        "or", "not", "no", "yes", "dr", "mr", "mrs", "ms", "st", "prof",
        "january", "february", "march", "april", "may", "june", "july",
        "august", "september", "october", "november", "december",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "test", "data", "local", "according", "note", "unverified", "fictional",
        "ce", "bce", "ad", "bc",
    }
)

_NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19", "twenty": "20", "thirty": "30",
    "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70",
    "eighty": "80", "ninety": "90",
}

_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+")
_YEAR_RE = re.compile(r"\b(1\d{3}|20\d{2})\b")
_ERA_YEAR_RE = re.compile(r"\b(\d{1,4})\s*(bce|ce|bc|ad)\b", flags=re.IGNORECASE)
_CENTURY_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\s+century\b", flags=re.IGNORECASE)
_NUM_RE = re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?\b")
_CAP_TOKEN_RE = re.compile(r"\b[A-Z][a-zA-Z]{1,}\b")


@dataclass(frozen=True)
class ExtractedFacts:
    dates: frozenset[str]
    numbers: frozenset[str]
    names: frozenset[str]


def normalize_text(text: str) -> str:
    """NFKC normalize, casefold, drop punctuation, collapse whitespace."""
    norm = unicodedata.normalize("NFKC", text or "")
    norm = norm.replace("\u2019", "'").replace("\u2018", "'")
    norm = norm.casefold()
    norm = _PUNCT_RE.sub(" ", norm)
    return _WS_RE.sub(" ", norm).strip()


def collapse_ws(text: str) -> str:
    return _WS_RE.sub(" ", unicodedata.normalize("NFKC", text or "")).strip()


def tokenize(text: str, drop_stopwords: bool = True) -> list[str]:
    tokens = normalize_text(text).split()
    if drop_stopwords:
        return [t for t in tokens if t not in _STOPWORDS]
    return tokens


def extract_facts(text: str) -> ExtractedFacts:
    """Extract dates/years, numeric values, and mid-sentence proper names."""
    clean = unicodedata.normalize("NFKC", text or "")
    dates: set[str] = set()
    date_spans: list[tuple[int, int]] = []

    for m in _ERA_YEAR_RE.finditer(clean):
        dates.add(f"{m.group(1)}{m.group(2).lower()}")
        date_spans.append(m.span())
    for m in _CENTURY_RE.finditer(clean):
        dates.add(f"{m.group(1)}c")
        date_spans.append(m.span())
    for m in _YEAR_RE.finditer(clean):
        dates.add(m.group(1))
        date_spans.append(m.span())

    def _in_date_span(span: tuple[int, int]) -> bool:
        return any(not (span[1] <= ds[0] or span[0] >= ds[1]) for ds in date_spans)

    numbers: set[str] = set()
    for m in _NUM_RE.finditer(clean):
        if _in_date_span(m.span()):
            continue
        numbers.add(m.group(0).replace(",", ""))

    for tok in normalize_text(clean).split():
        if tok in _NUMBER_WORDS:
            numbers.add(_NUMBER_WORDS[tok])

    names: set[str] = set()
    for m in _CAP_TOKEN_RE.finditer(clean):
        # Skip sentence-initial token (offset 0) to reduce false proper nouns.
        if m.start() == 0:
            continue
        low = m.group(0).casefold()
        if low in _NON_NAME_CAPS:
            continue
        names.add(low)

    return ExtractedFacts(
        dates=frozenset(dates),
        numbers=frozenset(numbers),
        names=frozenset(names),
    )


def compare_facts(
    claim_text: str,
    record_claim: str,
    record_excerpt: str,
) -> list[dict[str, object]]:
    """Return structured mismatches for any date, number, or name not backed by the record."""
    claim_facts = extract_facts(claim_text)
    record_facts = extract_facts(f"{record_claim} {record_excerpt}")
    mismatches: list[dict[str, object]] = []

    for d in sorted(claim_facts.dates - record_facts.dates):
        mismatches.append(
            {
                "kind": "date",
                "claim_value": d,
                "record_values": sorted(record_facts.dates),
            }
        )
    for n in sorted(claim_facts.numbers - record_facts.numbers):
        mismatches.append(
            {
                "kind": "number",
                "claim_value": n,
                "record_values": sorted(record_facts.numbers),
            }
        )
    # Only flag proper-name mismatch when the record itself names entities
    # (prevents spurious mismatch against records written in lowercase).
    if record_facts.names:
        for name in sorted(claim_facts.names - record_facts.names):
            mismatches.append(
                {
                    "kind": "name",
                    "claim_value": name,
                    "record_values": sorted(record_facts.names),
                }
            )
    return mismatches


def quote_exists_in_excerpt(quote: str, excerpt: str) -> bool:
    """Verify an LLM-quoted span exists verbatim (whitespace-normalized) in the record excerpt."""
    q = collapse_ws(quote).casefold()
    e = collapse_ws(excerpt).casefold()
    return bool(q) and q in e


def token_overlap_score(a: str, b: str) -> float:
    """Simple Jaccard overlap on non-stopword tokens for near-match ranking."""
    ta = set(tokenize(a))
    tb = set(tokenize(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)
