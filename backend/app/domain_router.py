"""Deterministic automatic domain router for Trinetra claims.

Maps any claim into one of the three citation domains:
  - inscriptions_archaeology
  - archives_history
  - mythology_oral_tradition
Also flags explicitly out-of-scope visitor logistics (fees, lockers, tickets, timings).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_OUT_OF_SCOPE_RE = re.compile(
    r"\b(locker|lockers|luggage|laggauge|baggage|cloak\s*room|ticket|tickets|fee|fees|"
    r"cost|price|rupee|rs\.?|parking|timing|timings|open\s+hours|dress\s+code|"
    r"darshan\s+pass|queue\s+wait|gps|directions|toilet|restroom|free\s+of\s+cost)\b",
    flags=re.IGNORECASE,
)

_MYTH_KW = frozenset(
    {
        "legend", "legends", "myth", "myths", "mythology", "folklore", "oral",
        "tradition", "traditions", "storyteller", "storytellers", "tale", "tales",
        "purana", "puranas", "epic", "divine", "miracle", "miraculous", "curse",
        "cursed", "blessing", "blessed", "goddess", "god", "deity", "demon",
        "sage", "saint", "dream", "vision", "chime", "chimes", "golden",
        "supernatural", "believed", "belief", "lore", "folk", "chant", "hymn",
        "sacred", "apparition", "incarnation", "avatar", "boon",
    }
)

_INSCRIPTION_KW = frozenset(
    {
        "inscription", "inscriptions", "epigraphy", "epigraphic", "engraved",
        "carved", "tablet", "stele", "pillar", "gopuram", "mandapa", "vimana",
        "shrine", "tower", "clocktower", "monument", "archaeology", "archaeological",
        "excavated", "excavation", "asi", "unesco", "dynasty", "chola", "pallava",
        "vijayanagara", "pandya", "hoysala", "built", "erected", "constructed",
        "completed", "copperplate", "granite", "sculpture", "relief", "architecture",
        "architectural", "sanctum", "bronze", "stone", "temple", "fort", "palace",
    }
)

_ARCHIVE_KW = frozenset(
    {
        "gazetteer", "gazetteers", "archive", "archives", "archival", "ledger",
        "treaty", "census", "charter", "manuscript", "register", "record",
        "records", "colonial", "madras", "british", "district", "report",
        "diary", "letter", "letters", "decree", "order", "document", "documented",
        "opened", "founded", "established", "inaugurated", "gazette", "act",
        "proclamation", "chronicle", "history", "historical", "published",
        "administration", "municipality", "revenue", "survey", "map",
    }
)

_WORD_RE = re.compile(r"[a-zA-Z]+")


@dataclass(frozen=True)
class DomainRoute:
    domain: str  # inscriptions_archaeology | archives_history | mythology_oral_tradition
    out_of_scope: bool
    reason: str


def classify_domain(claim_text: str) -> DomainRoute:
    """Classify a claim into one of the three domains (or flag out-of-scope logistics)."""
    text = (claim_text or "").strip()
    if _OUT_OF_SCOPE_RE.search(text):
        return DomainRoute(
            domain="archives_history",
            out_of_scope=True,
            reason=(
                "Trinetra covers heritage sites, history, and local tradition only. "
                "Visitor logistics, fees, lockers, and tickets are out of scope."
            ),
        )

    words = [w.casefold() for w in _WORD_RE.findall(text)]
    scores = {
        "mythology_oral_tradition": sum(1 for w in words if w in _MYTH_KW),
        "inscriptions_archaeology": sum(1 for w in words if w in _INSCRIPTION_KW),
        "archives_history": sum(1 for w in words if w in _ARCHIVE_KW),
    }

    best_domain = max(scores, key=lambda d: scores[d])
    best_score = scores[best_domain]
    if best_score == 0:
        return DomainRoute(
            domain="archives_history",
            out_of_scope=False,
            reason="No strong domain keyword; defaulted to archives_history.",
        )

    return DomainRoute(
        domain=best_domain,
        out_of_scope=False,
        reason=f"Matched {best_score} keyword(s) for {best_domain}.",
    )
