"""Sentence and atomic claim splitting (Rule 1)."""
from __future__ import annotations

import re

# ponytail: regex heuristic for abbreviations & independent clauses; upgrade to
# spaCy/stanza sentence segmentation only if real evaluation set shows split errors.
_ABBREV_RE = re.compile(
    r"\b(Dr|Mr|Mrs|Ms|St|Prof|Rev|Sr|Jr|c|ca|e\.g|i\.e|vs|No|Fig|Vol|p|pp)\.",
    flags=re.IGNORECASE,
)
_DECIMAL_RE = re.compile(r"(?<=\d)\.(?=\d)")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])(?:[\"'”’)\]]*)\s+")
_CLAUSE_COORD_RE = re.compile(
    r"(,\s+(?:and|but|while|whereas|which|so|therefore|thus)\s+|\s+(?:and|but|while|whereas)\s+)",
    flags=re.IGNORECASE,
)
_DOT_PLACEHOLDER = "\x00"

_VERB_CUES = frozenset(
    {
        "is", "are", "was", "were", "be", "been", "has", "have", "had",
        "can", "could", "will", "would", "may", "might", "must", "shall",
        "do", "does", "did", "built", "made", "held", "stood", "dug",
        "went", "came", "began", "became", "grew", "found", "gave", "took",
        "runs", "rings", "chimes", "opens", "closes", "holds", "contains",
        "marks", "shows", "lies", "sits", "stands", "dates", "records",
    }
)


def _has_clause_predicate(clause: str) -> bool:
    words = re.findall(r"[a-zA-Z]+", clause.casefold())
    if len(words) < 3:
        return False
    for w in words:
        if w in _VERB_CUES or (len(w) > 4 and w.endswith("ed")):
            return True
    return False


def split_sentences(script: str) -> list[str]:
    """Split a tour guide script into non-empty sentences."""
    text = (script or "").strip()
    if not text:
        return []

    protected = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", _DOT_PLACEHOLDER), text)
    protected = _DECIMAL_RE.sub(_DOT_PLACEHOLDER, protected)

    # Split on blank lines / newlines first so headings & bullets stay separate.
    sentences: list[str] = []
    for block in re.split(r"\r?\n+", protected):
        block = block.strip()
        if not block:
            continue
        for part in _SENT_SPLIT_RE.split(block):
            restored = part.replace(_DOT_PLACEHOLDER, ".").strip()
            if restored:
                sentences.append(restored)
    return sentences


def split_claims(sentence: str) -> list[str]:
    """Split a sentence into atomic claims without breaking simple noun lists."""
    text = (sentence or "").strip()
    if not text:
        return []

    # Semicolons reliably separate independent claims.
    semi_parts = [p.strip() for p in text.split(";") if p.strip()]
    claims: list[str] = []

    for part in semi_parts:
        pieces = _CLAUSE_COORD_RE.split(part)
        if len(pieces) == 1:
            claims.append(part)
            continue

        # Merge pieces greedily unless both sides look like independent clauses.
        current = pieces[0].strip()
        for sep, nxt in zip(pieces[1::2], pieces[2::2]):
            nxt = nxt.strip()
            if _has_clause_predicate(current) and _has_clause_predicate(nxt):
                if current:
                    claims.append(current)
                current = nxt
            else:
                current = f"{current}{sep}{nxt}" if current else nxt
        if current:
            claims.append(current)

    return claims
